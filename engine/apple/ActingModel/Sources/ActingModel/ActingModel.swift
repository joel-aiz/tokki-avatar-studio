import Accelerate
import Foundation
import llama

// The acting model on the device: a message's question (the engine builds it, as strings) is answered by llama.cpp the way
// the studio's llama-server answers it, so the same message is acted the same wherever it was judged.
//
// The studio starts the server with `llama-server -m <gguf> --reasoning off -c 4096 -np 1 -ngl 99` (studio.sh) and asks
// `/v1/chat/completions` with `temperature: 0`, a `grammar`, `max_tokens` and `logprobs: true` (chat_classify.ask_v4).
// What the server does with that was read in llama.cpp's sources (tools/server, common/sampling.cpp) and is done here
// step by step. The framework is built from the commit of the studio's server (engine/scripts/build-llama-apple.sh pins
// it: 5266f24), and on the Mac the server and this package then give the same log-probabilities to the last bit. (Two
// llama.cpp commits do not: 36a7391, a month later, moves a log-probability in its third decimal, with the same steps.)
// The parts that belong to a model family are the named constants below: Qwen (the v5 model, thinking switched off),
// and Gemma 4 (the base the acting adapter is put on), whose template llama.cpp's C function does not fill in (the server
// fills it with its Jinja engine), so its turns are written here as the server writes them.

/// An answer of the model.
public struct Generated: Sendable {
    /// The answer: the pieces joined. No special token's text is in it.
    public let text: String
    /// The answer's tokens in order, as the server lists them under `logprobs.content`: each one's text and the natural
    /// logarithm of its probability among the whole vocabulary. When the model ended its answer, the last entry is the end
    /// token with an empty piece (the server lists it so); there is none when the answer was cut at `maxTokens`.
    public let tokens: [(piece: String, logprob: Double)]
    /// How long the call took, from the request's text to the last token.
    public let seconds: Double
    /// ...of which reading the request (its text made into tokens and fed to the model) up to the first token's logits.
    public let promptSeconds: Double
    /// Whether the answer is whole: the model ended it (the last entry of `tokens` is the end token), or it stopped at
    /// `maxTokens` exactly where the grammar allows nothing more. `false` when `maxTokens` cut it short: lines may be
    /// missing — with the acting grammar the last line is the one that holds a harmful message back — so an app should
    /// not act on the verdict of an unfinished answer (ask again with a larger `maxTokens`, or treat it as a failure).
    public let finished: Bool
}

/// What failed. The cases carry no text of the request or of the answer.
public enum ActingModelError: Error, Equatable, Sendable {
    /// There is no file at the model's path.
    case modelNotFound
    /// The file is there but llama.cpp could not read it as a model.
    case modelUnreadable
    /// There is no file at an adapter's path.
    case adapterNotFound
    /// An adapter's file is there but llama.cpp could not read it as a LoRA adapter of this model.
    case adapterUnreadable
    /// The model was read but its working memory could not be made (not enough memory, as a rule).
    case contextFailed
    /// The request cannot be asked: `maxTokens` below 1, a NUL character in a text, or adapter scales that are not one
    /// finite number for each adapter.
    case requestInvalid
    /// The model's chat template is missing or is not one llama.cpp can fill in.
    case templateFailed
    /// The request and `maxTokens` do not fit in the model's working memory (`ActingModel.contextTokens` tokens), or one
    /// of its texts is longer than 64 KB of UTF-8.
    case requestTooLong
    /// The grammar does not parse.
    case grammarInvalid
    /// llama.cpp failed while computing, or the grammar left no token to go on with.
    case generationFailed
}

/// The acting model, loaded. Loading (`init`) and `generate` are blocking calls: load off the main thread
/// (`Task.detached { try ActingModel(path: url) }`), and `await` an answer from a task that may wait for it. Being an actor,
/// it answers one request at a time; the next waits for the one before it.
public actor ActingModel {
    /// `--reasoning off`: the server fills in the model's template with thinking switched off, and this model's template
    /// (Qwen) then opens the answer with an empty thinking block. Added after the answer's opening when the template has one.
    static let reasoningOffSuffix = "<think>\n\n</think>\n\n"
    /// How this model family's template marks a thinking block; a template without it gets no suffix.
    static let thinkingMark = "<think>"
    /// Gemma 4's turns, as the server's `/apply-template` gives them with thinking off (the template's `<|turn>` marks
    /// it): `<|turn>system\n{system}<turn|>\n<|turn>user\n{user}<turn|>\n<|turn>model\n`, each message trimmed.
    static let gemmaTurn = "<|turn>"
    static let gemmaTurnEnd = "<turn|>\n"
    /// The characters this model's template trims from both ends of a message (its `|trim`): C's `isspace` set.
    static let templateTrimmed: Set<UInt8> = [0x20, 0x09, 0x0A, 0x0B, 0x0C, 0x0D]
    /// The server keeps copies of this model family's memory (its recurrent layers cannot be taken back token by token)
    /// where the user's message starts and `promptTail` (and `promptTail + microBatch`) tokens before the prompt's end,
    /// and ends a batch at each of those places. Where the batches end moves a probability in its third decimal, so the
    /// prompt is fed in the same batches (server-context.cpp update_slots: `checkpoint_offsets`, `is_user_start`).
    static let promptTail = 4
    /// The server's (and llama.cpp's) default `n_ubatch`.
    static let microBatch = 512
    /// `logprobs: true` makes the server list the 20 most probable tokens beside each token (`top_logprobs`' default).
    /// The list is not returned here, but picking it out sets the order the server sums the probabilities in.
    static let topListed = 20
    /// `-ngl 99`: every layer on the GPU.
    static let gpuLayers: Int32 = 99
    /// `-c 4096`: the working memory in tokens. The server's size, so that a request the studio answers is not refused
    /// here. (The size changes no answer; a request and its answer are a few hundred tokens.)
    public static let contextTokens = 4096
    /// The server's (and llama.cpp's) default `n_batch`: no batch of the prompt is longer.
    static let batchTokens = 2048
    /// The longest text taken, in bytes of UTF-8, for each of `system`, `user` and `grammar`: 64 KB. Far more than the
    /// working memory holds (4096 tokens are some 16 KB of text; the acting grammar is half a KB), and refused before
    /// anything is done with the text.
    static let textBytes = 65_536

    /// Whether this model computes on the GPU (asked for, and there is one: not on the iOS simulator).
    nonisolated let usesGPU: Bool
    private let model: OpaquePointer
    private let context: OpaquePointer
    private let vocab: OpaquePointer
    private let vocabSize: Int
    /// Tokens the model's file tells samplers never to pick (the server's sampler chain gives them a bias of -infinity).
    private let suppressed: Set<llama_token>
    /// The empty device list of a model loaded without the GPU (llama.cpp reads it while loading; kept as long as the model).
    private let noDevices: UnsafeMutablePointer<ggml_backend_dev_t?>
    /// The LoRA adapters read with the model, in the order given (freed with the model).
    private let adapters: [OpaquePointer?]
    /// How many adapters were read with the model: `generate`'s `adapterScales` has one scale for each.
    public nonisolated let adapterCount: Int
    /// The system turn left in the model's memory by the request before, and the adapter scales it was computed with:
    /// the next request that opens with the same turn, at the same scales, goes on from it. The prompt is always fed in
    /// the same batches and the system turn is the first of them (`batchEnds`), so what is left is what would be computed
    /// again, to the bit: only the time is saved. Empty when there is none (a request failed or was cancelled).
    private var keptTurn: [llama_token] = []
    private var keptScales: [Float] = []

    /// Reads the model file. Blocking (a second or so; longer the first time after a restart): call it off the main thread.
    /// - Parameter gpu: `false` computes on the CPU only, as the iOS simulator always does. That is slower than the GPU
    ///   (about half a second for a message on the simulator; seconds on a Mac, whose slice of the framework is built
    ///   without NEON: engine/scripts/build-llama-apple.sh), and its arithmetic is another: of 21 answers a sentence's confidence differed by up to 0.07 (the texts were the same on the Mac; on
    ///   the simulator one answer had other levels). It shows that an app works, not how a device will act a message.
    /// - Parameter adapters: LoRA adapters of this model (GGUF), put on it as `llama-server --lora` does: each with the
    ///   scale `generate` is given (1 unless said), so one model serves several tasks (the acting adapter on to judge,
    ///   all off for the base's own work).
    public init(path: URL, adapters: [URL] = [], gpu: Bool = true) throws {
        guard FileManager.default.fileExists(atPath: path.path) else { throw ActingModelError.modelNotFound }
        guard adapters.allSatisfy({ FileManager.default.fileExists(atPath: $0.path) }) else { throw ActingModelError.adapterNotFound }
        _ = Self.backend

        let useGPU = Self.hasGPU && gpu
        let noDevices = UnsafeMutablePointer<ggml_backend_dev_t?>.allocate(capacity: 1)
        noDevices.initialize(to: nil)
        var modelParams = llama_model_default_params()
        modelParams.n_gpu_layers = useGPU ? Self.gpuLayers : 0
        if !useGPU { modelParams.devices = noDevices }
        guard let model = llama_model_load_from_file(path.path, modelParams) else {
            noDevices.deallocate()
            throw ActingModelError.modelUnreadable
        }
        // (an adapter belongs to its model: freed with it)
        let loaded = adapters.map { llama_adapter_lora_init(model, $0.path) }
        guard !loaded.contains(where: { $0 == nil }) else {
            llama_model_free(model)
            noDevices.deallocate()
            throw ActingModelError.adapterUnreadable
        }

        let threads = Int32(max(1, min(8, ProcessInfo.processInfo.activeProcessorCount - 2)))
        var contextParams = llama_context_default_params()
        contextParams.n_ctx = UInt32(Self.contextTokens)
        contextParams.n_batch = UInt32(Self.batchTokens)
        contextParams.n_threads = threads
        contextParams.n_threads_batch = threads
        contextParams.no_perf = true
        guard let context = llama_init_from_model(model, contextParams) else {
            llama_model_free(model)
            noDevices.deallocate()
            throw ActingModelError.contextFailed
        }
        guard let vocab = llama_model_get_vocab(model), llama_vocab_n_tokens(vocab) > 0 else {
            llama_free(context)
            llama_model_free(model)
            noDevices.deallocate()
            throw ActingModelError.modelUnreadable
        }

        var suppressedCount: Int32 = 0
        let suppressed = llama_vocab_get_suppress_tokens(vocab, &suppressedCount)
        self.suppressed = Set(UnsafeBufferPointer(start: suppressed, count: suppressed == nil ? 0 : Int(suppressedCount)))
        self.usesGPU = useGPU
        self.model = model
        self.context = context
        self.vocab = vocab
        self.vocabSize = Int(llama_vocab_n_tokens(vocab))
        self.noDevices = noDevices
        self.adapters = loaded
        self.adapterCount = loaded.count
    }

    deinit {
        llama_free(context)
        llama_model_free(model)
        noDevices.deallocate()
    }

    /// Whether llama.cpp can compute on the GPU here: not on the iOS simulator.
    private static var hasGPU: Bool {
        #if targetEnvironment(simulator)
        return false
        #else
        return true
        #endif
    }

    /// llama.cpp's start, once for the process. Its log (the model's layout, timings; a grammar's text when it fails to
    /// parse) is switched off: nothing of a request or an answer is written anywhere.
    private static let backend: Void = {
        llama_log_set({ _, _, _ in }, nil)
        llama_backend_init()
    }()

    /// Answers a request as the studio's server does: the model's chat template around `system` and `user`, thinking
    /// switched off, the most probable token the grammar allows each time (temperature 0), until the model ends its answer
    /// (a grammar that is complete leaves it nothing else) or `maxTokens` tokens were made (the end token counts as one).
    /// Blocking; when the calling task is cancelled it stops between two tokens and throws `CancellationError`.
    /// - Parameter grammar: GBNF with the rule `root`. An empty text constrains nothing.
    /// - Parameter maxTokens: the most tokens made. The grammar ends an answer by itself, so a larger number changes
    ///   nothing of an answer that ends within a smaller one; an answer it cuts short says so (`Generated.finished`).
    /// - Parameter adapterScales: the scale of each adapter read with the model, in their order (the server's request
    ///   `lora`); nil puts every one on at 1, as the server does when a request names none. 0 takes one off.
    public func generate(system: String, user: String, grammar: String, maxTokens: Int, adapterScales: [Float]? = nil) throws -> Generated {
        let start = DispatchTime.now().uptimeNanoseconds
        guard ![system, user, grammar].contains(where: { $0.utf8.count > Self.textBytes }) else {
            throw ActingModelError.requestTooLong
        }
        guard maxTokens >= 1, ![system, user, grammar].contains(where: { $0.utf8.contains(0) }) else {
            throw ActingModelError.requestInvalid
        }
        var scales = adapterScales ?? [Float](repeating: 1, count: adapters.count)
        guard scales.count == adapters.count, scales.allSatisfy(\.isFinite) else { throw ActingModelError.requestInvalid }
        try Task.checkCancellation()
        let text = try self.prompt(system: system, user: user)
        var prompt = try tokens(ofPrompt: text.whole)
        let beforeUser = try tokens(ofPrompt: text.beforeUser)
        guard prompt.count + maxTokens <= Self.contextTokens else { throw ActingModelError.requestTooLong }
        guard let grammarSampler = llama_sampler_init_grammar(vocab, grammar, "root") else { throw ActingModelError.grammarInvalid }
        defer { llama_sampler_free(grammarSampler) }

        // (the adapters' scales for this request; of another request's only the same system turn at the same scales is kept)
        var chosen = adapters
        let set = chosen.withUnsafeMutableBufferPointer { adapters in
            scales.withUnsafeMutableBufferPointer { llama_set_adapters_lora(context, adapters.baseAddress, adapters.count, $0.baseAddress) }
        }
        if set != 0 { throw ActingModelError.generationFailed }
        let userStart = prompt.starts(with: beforeUser) && beforeUser.count < prompt.count ? beforeUser.count : nil
        let memory = llama_get_memory(context)
        var fed = 0
        if let userStart, !keptTurn.isEmpty, keptTurn == beforeUser, keptScales == scales,
           llama_memory_seq_rm(memory, 0, llama_pos(userStart), -1) {
            fed = userStart
        } else {
            llama_memory_clear(memory, true)
        }
        keptTurn = []   // (until this request's prompt is in: a failure or a cancellation leaves nothing to go on from)
        for end in Self.batchEnds(count: prompt.count, userStart: userStart) where end > fed {
            try Task.checkCancellation()
            try decode(&prompt, fed..<end, output: end == prompt.count)
            fed = end
        }
        let prompted = DispatchTime.now().uptimeNanoseconds
        if userStart != nil {
            keptTurn = beforeUser
            keptScales = scales
        }

        var tokens: [(piece: String, logprob: Double)] = []
        var candidates: [llama_token_data] = []
        var unfinished: [UInt8] = []   // the bytes of a character whose last bytes are in a token still to come
        var made = 0
        var finished = false
        while true {
            try Task.checkCancellation()
            let (token, logprob) = try nextToken(grammarSampler, &candidates)
            llama_sampler_accept(grammarSampler, token)
            made += 1
            // server-context.cpp process_token: a token that ends inside a character is not listed; its bytes go out with
            // the token that completes the character. (The acting grammars are ASCII, where every token is listed.)
            unfinished += piece(token)
            if !Self.endsInsideACharacter(unfinished) {
                tokens.append((String(decoding: unfinished, as: UTF8.self), logprob))
                unfinished.removeAll(keepingCapacity: true)
            }
            if llama_vocab_is_eog(vocab, token) {
                finished = true
                break
            }
            if made >= maxTokens {
                finished = nothingMayFollow(grammarSampler, &candidates)
                break
            }
            var one = [token]
            try decode(&one, 0..<1, output: true)
        }
        return Generated(text: tokens.map(\.piece).joined(), tokens: tokens,
                         seconds: Double(DispatchTime.now().uptimeNanoseconds - start) / 1e9,
                         promptSeconds: Double(prompted - start) / 1e9, finished: finished)
    }

    /// Whether the grammar, where it stands, allows the answer's end and no token of text: the answer is whole although
    /// the end token was not made. (Asked once, when `maxTokens` stopped an answer; a grammar that constrains nothing
    /// allows everything, so an answer cut under it is never whole.)
    private func nothingMayFollow(_ grammar: UnsafeMutablePointer<llama_sampler>, _ candidates: inout [llama_token_data]) -> Bool {
        if candidates.count != vocabSize { candidates = [llama_token_data](repeating: llama_token_data(), count: vocabSize) }
        return candidates.withUnsafeMutableBufferPointer { all in
            guard var entry = all.baseAddress else { return false }
            for id in 0..<llama_token(vocabSize) {
                entry.pointee = llama_token_data(id: id, logit: 0, p: 0)
                entry += 1
            }
            var array = llama_token_data_array(data: all.baseAddress, size: all.count, selected: -1, sorted: false)
            llama_sampler_apply(grammar, &array)
            var endAllowed = false
            for candidate in all where candidate.logit != -Float.infinity {
                guard llama_vocab_is_eog(vocab, candidate.id) else { return false }
                endAllowed = true
            }
            return endAllowed
        }
    }

    /// The text the model reads: the model's template filled in with the two messages and the answer opened, as the
    /// server's `/apply-template` gives it for this model. `beforeUser` is its part before the user's message.
    private func prompt(system: String, user: String) throws -> (whole: String, beforeUser: String) {
        guard let template = llama_model_chat_template(model, nil) else { throw ActingModelError.templateFailed }
        if String(cString: template).contains(Self.gemmaTurn) {
            let beforeUser = Self.gemmaTurn + "system\n" + Self.trimmed(system) + Self.gemmaTurnEnd
            return (beforeUser + Self.gemmaTurn + "user\n" + Self.trimmed(user) + Self.gemmaTurnEnd + Self.gemmaTurn + "model\n", beforeUser)
        }
        let texts = ["system", Self.trimmed(system), "user", Self.trimmed(user)].map { strdup($0) }
        defer { texts.forEach { free($0) } }
        guard !texts.contains(nil) else { throw ActingModelError.templateFailed }
        let messages = [llama_chat_message(role: texts[0], content: texts[1]), llama_chat_message(role: texts[2], content: texts[3])]
        func filled(_ count: Int, openAnswer: Bool) throws -> String {
            // (llama_chat_apply_template returns the length it needs; the second round has it)
            var buffer = [CChar](repeating: 0, count: 2 * (system.utf8.count + user.utf8.count) + 256)
            guard let size = Int32(exactly: buffer.count) else { throw ActingModelError.requestTooLong }
            var length = llama_chat_apply_template(template, messages, count, openAnswer, &buffer, size)
            if length > size {
                buffer = [CChar](repeating: 0, count: Int(length))
                length = llama_chat_apply_template(template, messages, count, openAnswer, &buffer, length)
            }
            guard length > 0, length <= buffer.count else { throw ActingModelError.templateFailed }
            return String(decoding: buffer.prefix(Int(length)).map { UInt8(bitPattern: $0) }, as: UTF8.self)
        }
        var whole = try filled(2, openAnswer: true)
        if String(cString: template).contains(Self.thinkingMark) { whole += Self.reasoningOffSuffix }
        return (whole, try filled(1, openAnswer: false))
    }

    /// Where each batch of a prompt of `count` tokens ends (server-context.cpp update_slots, for a model whose memory
    /// cannot be taken back token by token; `userStart` is the index of the user's message's first token, when known).
    static func batchEnds(count: Int, userStart: Int?) -> [Int] {
        var ends: [Int] = []
        for end in 1...max(1, count) {
            let left = count - end
            if end == count || end == userStart || left == promptTail + microBatch || left == promptTail
                || end - (ends.last ?? 0) == batchTokens {
                ends.append(end)
            }
        }
        return ends
    }

    /// A message as the model's template passes it on: without the blanks at its ends (`templateTrimmed`).
    /// (llama_chat_apply_template fills the template in without them; the server's template engine trims.)
    static func trimmed(_ text: String) -> String {
        var bytes = Substring(text).utf8
        while let first = bytes.first, templateTrimmed.contains(first) { bytes.removeFirst() }
        while let last = bytes.last, templateTrimmed.contains(last) { bytes.removeLast() }
        return String(Substring(bytes))
    }

    /// The prompt's tokens. Special tokens written in the text are read as such, as the server reads its prompt.
    func tokens(ofPrompt prompt: String) throws -> [llama_token] {
        guard let bytes = Int32(exactly: prompt.utf8.count), let room = Int32(exactly: prompt.utf8.count + 8) else {
            throw ActingModelError.requestTooLong
        }
        var tokens = [llama_token](repeating: 0, count: Int(room))
        let count = llama_tokenize(vocab, prompt, bytes, &tokens, room, true, true)
        guard count > 0 else { throw ActingModelError.generationFailed }
        return Array(tokens.prefix(Int(count)))
    }

    /// Feeds `tokens[range]` to the model, after what it was fed since the memory was cleared. `output` asks for the
    /// logits after the last of them (the server asks for them only at the prompt's end and after each answer token).
    private func decode(_ tokens: inout [llama_token], _ range: Range<Int>, output: Bool) throws {
        var outputs = [Int8](repeating: 0, count: range.count)
        if output { outputs[outputs.count - 1] = 1 }
        let failed = tokens.withUnsafeMutableBufferPointer { tokens in
            outputs.withUnsafeMutableBufferPointer { outputs in
                llama_decode(context, llama_batch(n_tokens: Int32(range.count), token: tokens.baseAddress.map { $0 + range.lowerBound },
                                                  embd: nil, pos: nil, n_seq_id: nil, seq_id: nil, logits: outputs.baseAddress)) != 0
            }
        }
        if failed { throw ActingModelError.generationFailed }
    }

    /// The next token and the logarithm of its probability.
    ///
    /// The token (common/sampling.cpp common_sampler_sample, with the server's default chain at temperature 0, where only
    /// the highest logit is left): the highest of all; when the grammar refuses that one, the highest of those it allows.
    /// The probability (server-common.cpp get_token_probabilities, server-task.cpp logarithm; `post_sampling_probs` is
    /// off by default): the token's share in the softmax of the raw logits of the whole vocabulary, untouched by the
    /// grammar, in single precision as the server computes it.
    private func nextToken(_ grammar: UnsafeMutablePointer<llama_sampler>,
                           _ candidates: inout [llama_token_data]) throws -> (token: llama_token, logprob: Double) {
        guard let pointer = llama_get_logits_ith(context, -1) else { throw ActingModelError.generationFailed }
        let logits = UnsafeBufferPointer(start: pointer, count: vocabSize)

        // (the loops over the vocabulary, a quarter of a million tokens for every token made, are Accelerate's or run on
        //  bare pointers: an app built for debugging runs this package unoptimized)
        var token = Self.highest(logits.baseAddress, logits.count).index
        if suppressed.contains(llama_token(token)) || !allows(grammar, token) {
            if candidates.count != vocabSize { candidates = [llama_token_data](repeating: llama_token_data(), count: vocabSize) }
            try candidates.withUnsafeMutableBufferPointer { all in
                guard var entry = all.baseAddress, var logit = logits.baseAddress else { throw ActingModelError.generationFailed }
                for id in 0..<llama_token(vocabSize) {
                    entry.pointee = llama_token_data(id: id, logit: logit.pointee, p: 0)
                    entry += 1
                    logit += 1
                }
                var array = llama_token_data_array(data: all.baseAddress, size: all.count, selected: -1, sorted: false)
                llama_sampler_apply(grammar, &array)
                token = -1
                var tokenLogit = -Float.infinity
                for candidate in all where candidate.logit > tokenLogit && !suppressed.contains(candidate.id) {
                    token = Int(candidate.id)
                    tokenLogit = candidate.logit
                }
            }
            guard token >= 0 else { throw ActingModelError.generationFailed }
        }

        let probability = Self.share(of: token, in: logits)
        guard !probability.isNaN else { throw ActingModelError.generationFailed }
        // (the server writes the lowest float for a probability of 0: its JSON has no -infinity)
        return (llama_token(token), Double(probability == 0 ? -Float.greatestFiniteMagnitude : logf(probability)))
    }

    /// Whether the grammar, where it stands, allows this token next.
    private func allows(_ grammar: UnsafeMutablePointer<llama_sampler>, _ token: Int) -> Bool {
        var single = llama_token_data(id: llama_token(token), logit: 1, p: 0)
        withUnsafeMutablePointer(to: &single) {
            var array = llama_token_data_array(data: $0, size: 1, selected: -1, sorted: false)
            llama_sampler_apply(grammar, &array)
        }
        return single.logit != -Float.infinity
    }

    private static func highest(_ values: UnsafePointer<Float>?, _ count: Int) -> (value: Float, index: Int) {
        var value = -Float.infinity
        var index: vDSP_Length = 0
        if let values, count > 0 { vDSP_maxvi(values, 1, &value, &index, vDSP_Length(count)) }
        return (value, Int(index))
    }

    /// The share of a token in the softmax of all logits, as server-common.cpp get_token_probabilities computes it: in
    /// single precision, and summed in the order the server's `std::partial_sort` leaves the values in. (The order matters:
    /// a quarter of a million small terms added one by one to a sum near 1 are rounded differently in another order, which
    /// moves the logarithm in its fifth decimal.) The first `topListed` places hold the highest values, highest first;
    /// each later value that was higher than the lowest of those places changed places with it on the way.
    ///
    /// That order is what libc++'s `partial_sort` does (a heap of the first places, each later element swapped with the
    /// heap's top when it beats it; libstdc++ does the same), not something the C++ standard promises: the standard leaves
    /// the order of the elements after the sorted ones unspecified. A server built with a library that orders them
    /// otherwise would give log-probabilities up to about 7e-5 from these (what summing in token order gave), no more.
    static func share(of token: Int, in logits: UnsafeBufferPointer<Float>) -> Float {
        guard let base = logits.baseAddress, logits.count > 0 else { return 0 }
        let count = logits.count
        let top = min(topListed, count)
        var first = Array(logits[..<top])
        var moved: [(index: Int, value: Float)] = []   // later places and the value that was put there
        var lowest = first.min() ?? 0
        var start = top
        while start < count {   // (a stretch with nothing above the lowest is passed over)
            let end = min(start + 1024, count)
            if highest(base + start, end - start).value > lowest {
                for index in start..<end where base[index] > lowest {
                    moved.append((index, lowest))
                    first[first.firstIndex(of: lowest) ?? 0] = base[index]
                    lowest = first.min() ?? 0
                }
            }
            start = end
        }
        first.sort(by: >)

        let reference = first[0]
        var sum: Float = 0
        for value in first { sum += expf(value - reference) }
        var at = top
        for change in moved + [(count, 0)] {   // the unchanged values up to each changed place, then that one
            var value = base + at
            let end = base + change.index
            while value < end {
                sum += expf(value.pointee - reference)
                value += 1
            }
            if change.index < count { sum += expf(change.value - reference) }
            at = change.index + 1
        }
        return expf(base[token] - reference) / sum
    }

    /// A token's text as bytes; nothing for a special token (the end token among them).
    private func piece(_ token: llama_token) -> [UInt8] {
        var buffer = [CChar](repeating: 0, count: 64)
        var length = llama_token_to_piece(vocab, token, &buffer, Int32(buffer.count), 0, false)
        if length < 0 {
            buffer = [CChar](repeating: 0, count: Int(-length))
            length = llama_token_to_piece(vocab, token, &buffer, Int32(buffer.count), 0, false)
        }
        return buffer.prefix(Int(max(0, length))).map { UInt8(bitPattern: $0) }
    }

    /// Whether the bytes stop inside a UTF-8 character (server-common.cpp validate_utf8: one of the last bytes starts a
    /// character of 2 to 4 bytes that has not all of them yet).
    static func endsInsideACharacter(_ bytes: [UInt8]) -> Bool {
        for back in 1...4 where back <= bytes.count {
            let byte = bytes[bytes.count - back]
            if byte & 0xE0 == 0xC0, back < 2 { return true }
            if byte & 0xF0 == 0xE0, back < 3 { return true }
            if byte & 0xF8 == 0xF0, back < 4 { return true }
        }
        return false
    }
}

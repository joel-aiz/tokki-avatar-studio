import CryptoKit
import Foundation

/// Messages' acting kept on the disk to be played again (▶︎ beside a message): a file a message holding the piece of
/// both avatars' plans it was shown with (`Performance.cut`: no words of the chat in it). The files are in Caches (the
/// system may empty it when the disk runs low), in a folder of the bundle's acting data they were cut with: a plan is
/// read only by an engine of the same bundle, so the folders of other bundles are removed. Past `limit` bytes the files
/// used longest ago go first.
///
/// A file: the piece's length (s) on the first line, my plan's JSON on the second, the other's on the third (a plan's JSON
/// is written on one line).
final class ReplayStore {
    struct Replay {
        let me: Data
        let other: Data
        let length: Double
    }

    private let folder: URL
    private let limit: Int
    /// the files' reading, writing and removing, one at a time off the main thread
    private let queue = DispatchQueue(label: "dev.avatar.replays", qos: .utility)
    /// file name -> (bytes, last used)
    private var files: [String: (size: Int, used: Date)] = [:]

    /// `shared`: the bundle's shared.json (its acting data: what a plan is checked against).
    init(shared: Data, limit: Int) throws {
        let version = SHA256.hash(data: shared).prefix(8).map { String(format: "%02x", $0) }.joined()
        let root = try FileManager.default.url(for: .cachesDirectory, in: .userDomainMask, appropriateFor: nil, create: true)
            .appendingPathComponent("replays", isDirectory: true)
        folder = root.appendingPathComponent(version, isDirectory: true)
        self.limit = limit
        let manager = FileManager.default
        try manager.createDirectory(at: folder, withIntermediateDirectories: true)
        for old in try manager.contentsOfDirectory(at: root, includingPropertiesForKeys: nil) where old.lastPathComponent != version {
            try? manager.removeItem(at: old)
        }
        let keys: Set<URLResourceKey> = [.fileSizeKey, .contentModificationDateKey]
        for file in try manager.contentsOfDirectory(at: folder, includingPropertiesForKeys: Array(keys)) {
            let values = try file.resourceValues(forKeys: keys)
            files[file.lastPathComponent] = (values.fileSize ?? 0, values.contentModificationDate ?? .distantPast)
        }
    }

    /// The bytes kept and the number of files (the status of the store, for the log).
    var usage: (bytes: Int, count: Int) { queue.sync { (files.values.reduce(0) { $0 + $1.size }, files.count) } }

    /// Keeps a message's piece (`key`: the app's own name of the message), then removes the files used longest ago while
    /// the store is over its limit. `done` (on the main thread) is told whether it was written: a file that cannot be
    /// written is left out, and the message cannot be played again.
    func put(_ key: String, me: String, other: String, length: Double, done: @escaping (Bool) -> Void) {
        queue.async { [self] in
            let name = key + ".plan"
            let data = Data("\(length)\n\(me)\n\(other)".utf8)
            do {
                try data.write(to: folder.appendingPathComponent(name), options: .atomic)
            } catch {
                print("replay not kept (\(type(of: error)): \(error.localizedDescription))")
                DispatchQueue.main.async { done(false) }
                return
            }
            DispatchQueue.main.async { done(true) }
            files[name] = (data.count, Date())
            var total = files.values.reduce(0) { $0 + $1.size }
            for (old, file) in files.sorted(by: { $0.value.used < $1.value.used }) where total > limit && old != name {
                try? FileManager.default.removeItem(at: folder.appendingPathComponent(old))
                files[old] = nil
                total -= file.size
            }
        }
    }

    /// A message's piece, or nil when it was not kept, was removed or cannot be read; `done` is called on the main thread.
    /// Reading it makes it the one used last.
    func get(_ key: String, done: @escaping (Replay?) -> Void) {
        queue.async { [self] in
            let name = key + ".plan"
            let file = folder.appendingPathComponent(name)
            var replay: Replay?
            do {
                let data = try Data(contentsOf: file)
                let parts = data.split(separator: UInt8(ascii: "\n"), maxSplits: 2, omittingEmptySubsequences: false)
                if parts.count == 3, let length = Double(String(decoding: parts[0], as: UTF8.self)) {
                    replay = Replay(me: Data(parts[1]), other: Data(parts[2]), length: length)
                    let now = Date()
                    try? FileManager.default.setAttributes([.modificationDate: now], ofItemAtPath: file.path)
                    files[name] = (data.count, now)
                } else {
                    print("replay unreadable (\(name): \(parts.count) parts, \(data.count) bytes)")
                }
            } catch {
                // (the file's name is the chat's own and the message's number: no words)
                print("replay missing (\(name), kept here: \(files[name] != nil), \(files.count) files): \(error.localizedDescription)")
            }
            DispatchQueue.main.async { done(replay) }
        }
    }
}

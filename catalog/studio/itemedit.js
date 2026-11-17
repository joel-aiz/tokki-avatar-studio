// Avatar Studio: the item editor (mode "itemedit", #panel-itemedit), opened from the 악세사리 · 바디템 list's bar.
// One of the studio's scripts (catalog/viewer.html loads them in order): they share one scope, so what one
// declares at its top level the others use (it is loaded after items.js: the card, the preview, pickItem).
// Three columns as 모션 만들기's: the preview (the item alone, cut to its area, or on 편집's avatar) with the player and
// 「모션 재생」; the request and the plan card; the item, 저장 · 되돌리기 and the reason 저장 cannot go. The tab of the item
// stays pressed and takes back to the list; leaving with the card changed since it came asks first (its state is
// dropped on leaving).
"use strict";

  let itemEditTab = "accitems";  // the list the editor came from (pressed while it is open; 「← 목록」 goes back to it)

  // the tab whose slots have the slot
  const itemTabOf = (slot) => Object.keys(ITEM_TABS).find((t) => ITEM_TABS[t].includes(slot)) || "accitems";
  // 생성 / 수정 (the list's bar): the editor opened on that item, its saved settings as the card, the item alone on the
  // preview. Asked first when the editor is open on another card changed since it came
  async function openItemEditor(id) {
    if (mode === "itemedit" && !itemEditLeaveOk()) return false;
    const slot = Object.values(ITEM_TABS).flat().find((k) => slots[k]?.items.some((i) => i.id === id));
    itemEditTab = itemsMode() ? mode : itemTabOf(slot);
    dropItem();
    itemsAlone = true;
    itemsAnim = null;
    itemsLottie = null;
    setMode("itemedit");
    await pickItem(id);
    return true;
  }
  // whether the editor may be left: nothing changed on the card since it came, or a yes
  function itemEditLeaveOk() {
    if (!itemsInfo || !itemsChangedSince()) return true;
    return confirm(`${itemsInfo.item}의 저장하지 않은 연출안을 버릴까요?`);
  }
  $("itemedit-back").onclick = () => { if (itemEditLeaveOk()) setMode(itemEditTab); };

  // the preview's switch: the item alone (the default) or on 편집's avatar; 「모션 재생」 plays it from the start
  $("btn-itemedit-alone").onclick = () => { itemsAlone = true; renderItemsPreview(); };
  $("btn-itemedit-avatar").onclick = () => { itemsAlone = false; renderItemsPreview(); };
  $("btn-itemedit-play").onclick = () => { if (itemsLottie) playItemsLottie(itemsLottie, itemsAlone || !itemsFaceMoves()); };

  // the preview and its player moved into the editor's left column, and back (as createPlaceStage does for the maker)
  function itemEditPlaceStage(inEditor) {
    const holder = $("frame").parentElement, player = $("player");
    if (!holder) return;
    if (inEditor) { if (holder.parentElement !== $("itemedit-stage")) $("itemedit-views").after(holder, player); }
    else if (holder.parentElement === $("itemedit-stage")) $("current").after(holder, player);
  }

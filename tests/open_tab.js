// The studio's tab opened as a person does: its menu, then the tab (a menu of one tab shows none under it).
module.exports = async (page, mode) => {
  const sel = `#modes button[data-mode="${mode}"]`;
  await page.click(`#menus button[data-menu="${await page.$eval(sel, (b) => b.parentElement.dataset.menu)}"]`);
  if (await page.$eval(sel, (b) => b.offsetParent !== null)) await page.click(sel);
};

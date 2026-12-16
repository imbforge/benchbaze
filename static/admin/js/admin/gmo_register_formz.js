const equalizeGmoRegisterMainTableWidths = () => {
  const tables = [...document.querySelectorAll(".gmo-register-main-table")];

  tables.forEach((table) => (table.style.width = ""));

  if (!tables.length) return;

  const widestTable = Math.max(
    ...tables.map((table) => table.getBoundingClientRect().width)
  );

  tables.forEach((table) => (table.style.width = `${widestTable}px`));
};

window.addEventListener("load", equalizeGmoRegisterMainTableWidths);
window.addEventListener("resize", equalizeGmoRegisterMainTableWidths);

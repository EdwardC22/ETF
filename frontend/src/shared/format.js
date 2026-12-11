export function fmtDate(yyyymmdd) {
  if (!yyyymmdd || yyyymmdd.length !== 8) return yyyymmdd || "--";
  return `${yyyymmdd.slice(0, 4)}-${yyyymmdd.slice(4, 6)}-${yyyymmdd.slice(6, 8)}`;
}

export function fmtNum(v, digits = 2, signed = false) {
  if (v === null || v === undefined || Number.isNaN(Number(v))) return "--";
  const num = Number(v);
  const s = num.toLocaleString("zh-CN", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
  if (signed && num > 0) return "+" + s;
  return s;
}

export function fmtVol(v, unit = "") {
  if (v === null || v === undefined || Number.isNaN(Number(v))) return "--";
  const num = Number(v);
  let text;
  if (Math.abs(num) >= 1e8) text = fmtNum(num / 1e8, 2) + "亿";
  else if (Math.abs(num) >= 1e4) text = fmtNum(num / 1e4, 2) + "万";
  else text = fmtNum(num, 0);
  return unit ? `${text}${unit}` : text;
}

export function fmtAmountWan(v) {
  if (v === null || v === undefined || Number.isNaN(Number(v))) return "--";
  const num = Number(v);
  if (Math.abs(num) >= 1e4) return `${fmtNum(num / 1e4, 2)} 亿`;
  return `${fmtNum(num, 2)} 万`;
}

export function fmtFlowWan(v, signed = false) {
  if (v === null || v === undefined || Number.isNaN(Number(v))) return "--";
  const num = Number(v);
  if (Math.abs(num) >= 1e4) return `${fmtNum(num / 1e4, 2, signed)} 亿`;
  return `${fmtNum(num, 2, signed)} 万`;
}

export function clsSign(v) {
  if (v === null || v === undefined || Number(v) === 0) return "";
  return Number(v) > 0 ? "pos" : "neg";
}

export function downloadCsv(filename, headers, rows) {
  const lines = [headers.join(",")];
  for (const row of rows) {
    lines.push(row.join(","));
  }
  const blob = new Blob(["\ufeff" + lines.join("\r\n")], {
    type: "text/csv;charset=utf-8;",
  });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = filename;
  a.click();
  URL.revokeObjectURL(a.href);
}

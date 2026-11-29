/** Format integer paise as Indian Rupees without floating-point arithmetic. */
export function formatPaiseToRupees(paise: number): string {
  const safe = Math.trunc(paise);
  const sign = safe < 0 ? "-" : "";
  const abs = Math.abs(safe);
  const rupees = Math.floor(abs / 100);
  const rem = abs % 100;
  const formattedRupees = rupees.toLocaleString("en-IN");
  return rem === 0
    ? `${sign}\u20B9${formattedRupees}`
    : `${sign}\u20B9${formattedRupees}.${String(rem).padStart(2, "0")}`;
}


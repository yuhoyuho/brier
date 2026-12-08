// Display helpers. Trading dates stay plain strings; instants are always shown in KST.

const TRADE_DATE = /^(\d{4})-(\d{2})-(\d{2})$/;

const kstParts = new Intl.DateTimeFormat("en-CA", {
  timeZone: "Asia/Seoul",
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
  hour: "2-digit",
  minute: "2-digit",
  hourCycle: "h23",
});

/** A KST trading date (`YYYY-MM-DD`). Never converted through a UTC timestamp. */
export function formatTradeDate(value: string): string {
  if (!TRADE_DATE.test(value)) throw new Error(`거래일 형식이 아니야: ${value}`);
  return value;
}

/** The calendar month (`YYYY-MM`) a trading date belongs to. */
export function tradeMonth(value: string): string {
  return formatTradeDate(value).slice(0, 7);
}

/** An offset-aware ISO 8601 instant rendered as `YYYY-MM-DD HH:mm KST`. */
export function formatKst(isoInstant: string): string {
  if (!/(Z|[+-]\d{2}:\d{2})$/.test(isoInstant)) {
    throw new Error(`시각에 오프셋이 필요해: ${isoInstant}`);
  }
  const instant = new Date(isoInstant);
  if (Number.isNaN(instant.getTime())) throw new Error(`잘못된 시각: ${isoInstant}`);
  const part = (type: Intl.DateTimeFormatPartTypes) =>
    kstParts.formatToParts(instant).find((entry) => entry.type === type)?.value ?? "";
  return `${part("year")}-${part("month")}-${part("day")} ${part("hour")}:${part("minute")} KST`;
}

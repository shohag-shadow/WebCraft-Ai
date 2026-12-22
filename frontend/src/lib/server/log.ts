type LogValue = string | number | boolean | null | undefined;

type LogFields = Record<string, LogValue>;

function write(
  level: "info" | "warn" | "error",
  message: string,
  fields: LogFields = {},
) {
  const entry = {
    time: new Date().toISOString(),
    level,
    service: "frontend",
    message,
    ...fields,
  };
  const line = JSON.stringify(entry);
  if (level === "error") console.error(line);
  else if (level === "warn") console.warn(line);
  else console.info(line);
}

export const serverLog = {
  info: (message: string, fields?: LogFields) => write("info", message, fields),
  warn: (message: string, fields?: LogFields) => write("warn", message, fields),
  error: (message: string, fields?: LogFields) => write("error", message, fields),
};

import dayjs from 'dayjs';
import customParseFormat from 'dayjs/plugin/customParseFormat';

dayjs.extend(customParseFormat);

export function bookingDurationMinutes(start: string, end: string): number {
  for (const value of [start, end]) {
    if (!dayjs(value.slice(0, 10), 'YYYY-MM-DD', true).isValid()) {
      throw new RangeError('Fecha de reserva no válida');
    }
  }
  const minutes = dayjs(end).diff(dayjs(start), 'minute', true);
  if (!Number.isFinite(minutes) || minutes < 0) {
    throw new RangeError('Intervalo de reserva no válido');
  }
  return minutes;
}

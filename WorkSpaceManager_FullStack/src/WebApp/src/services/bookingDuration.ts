import dayjs from 'dayjs';

export function bookingDurationMinutes(start: string, end: string): number {
  const minutes = dayjs(end).diff(dayjs(start), 'minute', true);
  if (!Number.isFinite(minutes) || minutes < 0) {
    throw new RangeError('Intervalo de reserva no válido');
  }
  return minutes;
}

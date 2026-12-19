import { bookingDurationMinutes } from './bookingDuration';

describe('bookingDurationMinutes', () => {
  it('calcula los minutos de una reserva que termina al día siguiente', () => {
    expect(bookingDurationMinutes('2026-12-16T23:45:00Z', '2026-12-17T01:15:00Z')).toBe(90);
  });

  it('rechaza un intervalo invertido', () => {
    expect(() => bookingDurationMinutes('2026-12-17', '2026-12-16')).toThrow(RangeError);
  });

  it('rechaza fechas inexistentes aunque el calendario las normalice', () => {
    expect(() => bookingDurationMinutes('2026-02-30', '2026-03-04')).toThrow(RangeError);
  });

  it('rechaza una fecha inválida', () => {
    expect(() => bookingDurationMinutes('abc', '2026-12-16')).toThrow(RangeError);
  });
});

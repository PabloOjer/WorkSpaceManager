import { formatDate } from './formatDate';

describe('formatDate', () => {
  it('formatea una fecha ISO', () => {
    expect(formatDate('2026-12-16T09:05:00')).toBe('16/12/2026 09:05');
  });
});

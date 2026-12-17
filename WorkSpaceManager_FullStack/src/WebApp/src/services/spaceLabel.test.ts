import { spaceLabel } from './spaceLabel';

test('etiqueta de espacio', () => {
  expect(spaceLabel('Sala 1', 8)).toBe('Sala 1 (8 puestos)');
});

import http from 'http';
import { AddressInfo } from 'net';

let server: http.Server;
let received: { method?: string; url?: string; auth?: string }[] = [];

beforeAll(async () => {
  server = http.createServer((req, res) => {
    received.push({ method: req.method, url: req.url, auth: req.headers.authorization });
    res.setHeader('Access-Control-Allow-Origin', '*');
    res.setHeader('Access-Control-Allow-Headers', '*');
    res.setHeader('Access-Control-Allow-Methods', '*');
    if (req.method === 'OPTIONS') {
      res.writeHead(204);
      res.end();
      return;
    }
    res.setHeader('Content-Type', 'application/json');
    res.end(JSON.stringify({ success: true, data: [{ id: 'b1', resourceType: 'Desk' }] }));
  });
  await new Promise<void>((resolve) => server.listen(0, '127.0.0.1', resolve));
  process.env.REACT_APP_API_URL = `http://127.0.0.1:${(server.address() as AddressInfo).port}`;
});

afterAll(async () => {
  await new Promise((resolve) => server.close(resolve));
});

describe('bookingService contra un servidor HTTP local', () => {
  it('pide las reservas del usuario con el token de autorización', async () => {
    localStorage.setItem('access_token', 'token-de-prueba');
    const service = (await import('./bookingService')).default;
    const result = await service.getMyBookings();
    expect(result.success).toBe(true);
    expect(result.data).toHaveLength(1);
    const call = received.find((r) => r.method === 'GET');
    expect(call?.url).toBe('/api/bookings/my-bookings');
    expect(call?.auth).toBe('Bearer token-de-prueba');
  });

  it('crea una reserva con POST', async () => {
    const service = (await import('./bookingService')).default;
    await service.createBooking({
      resourceType: 'Desk',
      resourceId: 'd1',
      startTime: '2026-12-16T09:00:00',
      endTime: '2026-12-16T10:00:00',
    });
    expect(received.some((r) => r.method === 'POST' && r.url === '/api/bookings')).toBe(true);
  });
});

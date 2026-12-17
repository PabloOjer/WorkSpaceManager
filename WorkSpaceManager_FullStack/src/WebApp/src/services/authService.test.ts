import authService from './authService';

const encode = (value: object): string =>
  Buffer.from(JSON.stringify(value)).toString('base64').replace(/=+$/, '');

const buildToken = (payload: object): string =>
  `${encode({ alg: 'none', typ: 'JWT' })}.${encode(payload)}.firma`;

const inSeconds = (seconds: number): number => Math.floor(Date.now() / 1000) + seconds;

describe('authService', () => {
  beforeEach(() => {
    localStorage.clear();
  });

  it('no autentica sin token', () => {
    expect(authService.isAuthenticated()).toBe(false);
  });

  it('autentica con un token vigente', () => {
    localStorage.setItem('access_token', buildToken({ sub: 'u1', exp: inSeconds(600) }));
    expect(authService.isAuthenticated()).toBe(true);
  });

  it('rechaza un token caducado', () => {
    localStorage.setItem('access_token', buildToken({ sub: 'u1', exp: inSeconds(-10) }));
    expect(authService.isAuthenticated()).toBe(false);
  });

  it('devuelve los roles del token', () => {
    localStorage.setItem('access_token', buildToken({ sub: 'u1', roles: ['Admin'], exp: inSeconds(600) }));
    expect(authService.hasRole('Admin')).toBe(true);
    expect(authService.hasRole('User')).toBe(false);
  });

  it('logout borra los tokens', () => {
    localStorage.setItem('access_token', 'a');
    localStorage.setItem('refresh_token', 'b');
    authService.logout();
    expect(localStorage.getItem('access_token')).toBeNull();
    expect(localStorage.getItem('refresh_token')).toBeNull();
  });

  it('ignora un token mal formado', () => {
    localStorage.setItem('access_token', 'no-es-un-jwt');
    expect(authService.getCurrentUser()).toBeNull();
  });
});

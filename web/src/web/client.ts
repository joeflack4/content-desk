// The calls of the web version: accounts and teams. The routes are in desk/web/.
import { call } from '../api';

export interface TeamName { id: number; name: string }
export interface Me {
  mode: 'web' | 'local';
  account: { name: string; email: string; verified: boolean } | null;
  teams: TeamName[];
  email_works: boolean;
  connect: { github: boolean; drive: boolean };
}
export interface Member { id: number; name: string; email: string; you: boolean }
export interface OpenInvite { id: number; email: string; expires_at: string }
export interface TeamDetail extends TeamName { members: Member[]; invites: OpenInvite[]; connection: { kind: string; repo: string } | null }
export interface Repos { team: number; repos: string[]; ticket: string; install: string }
export interface NewInvite extends OpenInvite { link: string; mailed: boolean }
export interface Use { id: string; name: string; used: number; limit: number; unit: string; resets_at: string | null; share: number; note: string }
export interface Usage { usage: Use[]; unavailable: string[] }

const get = <T,>(url: string, team?: number) => call<T>('GET', url, undefined, team ?? null);
const post = <T = unknown,>(url: string, body: unknown = {}) => call<T>('POST', url, body);

export const client = {
  me: () => get<Me>('/api/me'),
  signUp: (body: { name: string; email: string; password: string; team?: string; invite?: string }) => post<{ signed_in: boolean; team?: number }>('/api/auth/signup', body),
  signIn: (email: string, password: string) => post('/api/auth/signin', { email, password }),
  signOut: () => post('/api/auth/signout'),
  verify: (token: string) => post('/api/auth/verify', { token }),
  verifyAgain: () => post('/api/auth/verify/send'),
  forgot: (email: string) => post('/api/auth/forgot', { email }),
  reset: (token: string, password: string) => post('/api/auth/reset', { token, password }),
  changePassword: (current: string, password: string) => post('/api/account/password', { current, password }),
  changeName: (name: string) => call('PATCH', '/api/account', { name }),
  usage: (team: number) => get<Usage>('/api/account/usage', team),
  makeTeam: (name: string) => post<TeamName>('/api/teams', { name }),
  team: (id: number) => get<TeamDetail>(`/api/teams/${id}`),
  renameTeam: (id: number, name: string) => call<TeamDetail>('PATCH', `/api/teams/${id}`, { name }),
  invite: (team: number, email: string) => post<NewInvite>(`/api/teams/${team}/invites`, { email }),
  withdraw: (team: number, invite: number) => call<TeamDetail>('DELETE', `/api/teams/${team}/invites/${invite}`),
  leave: (team: number) => post(`/api/teams/${team}/leave`),
  githubStart: (team: number) => post<{ url: string }>(`/api/teams/${team}/github/start`),
  githubRepos: (code: string, state: string) => post<Repos>('/api/teams/github/repos', { code, state }),
  githubConnect: (team: number, ticket: string, repo: string) => post<{ repo: string; files: number }>(`/api/teams/${team}/github/connect`, { ticket, repo }),
  disconnect: (team: number) => call('DELETE', `/api/teams/${team}/connection`),
  readInvite: (token: string) => post<{ team: string }>('/api/invites/read', { token }),
  acceptInvite: (token: string) => post<TeamName>('/api/invites/accept', { token }),
};

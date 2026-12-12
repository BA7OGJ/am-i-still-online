/**
 * 管理端会话（Token 只存在 sessionStorage）。
 *
 * 刻意不用 localStorage：管理 Token 是最高权限凭据，
 * 关闭标签页就该失效，避免共享电脑上长期留存。
 */

const KEY = "presence:admin:token";

export function loadToken(): string | null {
  try {
    return sessionStorage.getItem(KEY);
  } catch {
    return null;
  }
}

export function saveToken(token: string): void {
  try {
    sessionStorage.setItem(KEY, token);
  } catch {
    // 隐私模式 / 存储被禁用：本次仍可继续，只是刷新后要重新输入。
  }
}

export function clearToken(): void {
  try {
    sessionStorage.removeItem(KEY);
  } catch {
    // 忽略
  }
}

export type AuthField = 'email' | 'password';
export type AuthErrors = Partial<Record<AuthField, string>>;

export function credentialTransportError(apiUrl: string, pageUrl: string): string | null {
  try {
    if (new URL(pageUrl).protocol !== 'https:' || new URL(apiUrl, pageUrl).protocol !== 'https:') {
      return 'Secure sign-in requires HTTPS for both the app and API. Use the HTTPS startup commands in README.md.';
    }
    return null;
  } catch { return 'The API URL is invalid. Check NEXT_PUBLIC_API_URL.'; }
}

export function credentialRequest(email: string, password: string): RequestInit {
  return { method: 'POST', redirect: 'error', cache: 'no-store', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ email: email.trim().toLowerCase(), password }) };
}

export function validateCredentials(email: string, password: string): AuthErrors {
  const errors: AuthErrors = {};
  const normalized = email.trim();
  if (!normalized) errors.email = 'Email is required.';
  else if (Array.from(normalized).length > 254 || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(normalized)) {
    errors.email = 'Enter a valid email address, such as name@example.com.';
  }
  const length = Array.from(password).length;
  if (!length) errors.password = 'Password is required.';
  else if (length < 10) errors.password = 'Password must contain at least 10 characters.';
  else if (length > 200) errors.password = 'Password must contain no more than 200 characters.';
  return errors;
}

export function readAuthError(data: unknown): { message: string; fields: AuthErrors } {
  const fields: AuthErrors = {};
  if (!data || typeof data !== 'object') return { message: 'Could not sign in. Please retry.', fields };
  const detail = (data as { detail?: unknown }).detail;
  if (typeof detail === 'string') return { message: detail, fields };
  if (Array.isArray(detail)) {
    for (const error of detail) {
      if (!error || !Array.isArray(error.loc)) continue;
      const field: unknown = error.loc[error.loc.length - 1];
      if ((field === 'email' || field === 'password') && typeof error.msg === 'string') fields[field] = error.msg;
    }
  }
  return { message: Object.keys(fields).length ? 'Please correct the highlighted fields.' : 'The account request was invalid. Please check your details and retry.', fields };
}

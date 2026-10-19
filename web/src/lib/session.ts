// Holds the in-memory access token and de-duplicates refreshes outside React's render cycle.
export class Session {
  private accessToken: string | null = null;
  private inFlight: Promise<string | null> | null = null;

  constructor(
    private readonly requestNewToken: () => Promise<string>,
    private readonly onExpired: () => void,
  ) {}

  get token(): string | null {
    return this.accessToken;
  }

  setToken(token: string | null): void {
    this.accessToken = token;
  }

  // Refresh tokens rotate and are single use, so concurrent callers must share one request.
  refresh(): Promise<string | null> {
    this.inFlight ??= this.requestNewToken()
      .then((token) => {
        this.accessToken = token;
        return token;
      })
      .catch(() => {
        this.accessToken = null;
        return null;
      })
      .finally(() => {
        this.inFlight = null;
      });
    return this.inFlight;
  }

  async refreshOrExpire(): Promise<string | null> {
    const token = await this.refresh();
    if (!token) this.onExpired();
    return token;
  }
}

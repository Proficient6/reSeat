import { httpClient } from "./http";

export function realApi(baseUrl: string, accessToken?: () => Promise<string>) {
  return httpClient(baseUrl, "SOLVER", accessToken
    ? async () => ({ Authorization: `Bearer ${await accessToken()}` })
    : undefined);
}

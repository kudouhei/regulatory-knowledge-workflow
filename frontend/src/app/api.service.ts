import { HttpClient, HttpErrorResponse } from "@angular/common/http";
import { Injectable, inject } from "@angular/core";
import { firstValueFrom } from "rxjs";
import {
  Analysis,
  Decision,
  Integrations,
  SearchResult,
  Workspace,
} from "./models";

/** One transport boundary: components never know how JSON requests are built. */
@Injectable({ providedIn: "root" })
export class ApiService {
  private readonly http = inject(HttpClient);
  workspace(): Promise<Workspace> {
    return firstValueFrom(this.http.get<Workspace>("/api/workspace"));
  }
  integrations(): Promise<Integrations> {
    return firstValueFrom(this.http.get<Integrations>("/api/integrations"));
  }
  analyses(): Promise<Analysis[]> {
    return firstValueFrom(this.http.get<Analysis[]>("/api/analyses"));
  }
  analysis(id: string): Promise<Analysis> {
    return firstValueFrom(
      this.http.get<Analysis>(`/api/analyses/${encodeURIComponent(id)}`),
    );
  }
  analyse(scenario_id: string): Promise<Analysis> {
    return firstValueFrom(
      this.http.post<Analysis>("/api/analyses", { scenario_id }),
    );
  }
  search(question: string): Promise<SearchResult> {
    return firstValueFrom(
      this.http.post<SearchResult>("/api/search", { question }),
    );
  }
  review(
    id: string,
    decision: Decision,
    reviewer: string,
    rationale: string,
    graph_revision: string,
  ): Promise<Analysis> {
    return firstValueFrom(
      this.http.post<Analysis>(
        `/api/analyses/${encodeURIComponent(id)}/review`,
        { decision, reviewer, rationale, graph_revision },
      ),
    );
  }
  exportURL(id: string): string {
    return `/api/analyses/${encodeURIComponent(id)}/export`;
  }
}

export function errorMessage(error: unknown): string {
  if (error instanceof HttpErrorResponse) {
    const detail: unknown = error.error?.detail;
    return typeof detail === "string"
      ? detail
      : detail
        ? JSON.stringify(detail)
        : `Request failed (${error.status || "connection unavailable"}).`;
  }
  return error instanceof Error ? error.message : "Something went wrong.";
}

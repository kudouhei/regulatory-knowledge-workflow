import { Component, OnInit, inject, signal } from "@angular/core";
import { ApiService, errorMessage } from "./api.service";
import {
  Analysis,
  Integrations,
  IntegrationStatus,
  Source,
  Workspace,
} from "./models";
import { ImpactComponent } from "./impact.component";
import { KnowledgeComponent } from "./knowledge.component";
import { HistoryComponent } from "./history.component";

type View = "impact" | "knowledge" | "history";

@Component({
  selector: "app-root",
  standalone: true,
  imports: [ImpactComponent, KnowledgeComponent, HistoryComponent],
  template: `
    <a class="skip-link" href="#main">Skip to workspace</a>
    <div class="app-shell">
      <aside class="sidebar" aria-label="Workspace navigation">
        <a class="brand" href="/" aria-label="RegTrace home"
          ><span class="brand-mark" aria-hidden="true"
            ><i></i><i></i><i></i></span
          ><span>RegTrace<small>ASSURANCE WORKBENCH</small></span></a
        >
        <div class="workspace-label">DEMO WORKSPACE</div>
        <div class="workspace-name">
          <span class="workspace-icon" aria-hidden="true">L</span>
          <div>Luxembourg<small>Financial services · sample data</small></div>
        </div>
        <nav class="navigation" aria-label="Views">
          @for (item of navigation; track item.id) {
            <button
              type="button"
              class="nav-item"
              [class.active]="view() === item.id"
              [attr.aria-current]="view() === item.id ? 'page' : null"
              (click)="show(item.id)"
            >
              <span aria-hidden="true">{{ item.icon }}</span
              >{{ item.label }}
              @if (item.id === "history") {
                <span class="nav-count">{{ history().length }}</span>
              }
            </button>
          }
        </nav>
        <div class="sidebar-note">
          <span class="eyebrow">A SMALL, EXPLICIT GRAPH</span>
          <p>Every dependency has a reason. Every decision has a reviewer.</p>
          <a href="/docs" target="_blank" rel="noopener"
            >Explore the API <span aria-hidden="true">↗</span></a
          >
        </div>
        <div class="local-label">
          <span class="status-dot" aria-hidden="true"></span>Local demo<span>{{
            workspace()
              ? "Connected"
              : sourcesLoaded()
                ? "Sources ready"
                : refreshing()
                  ? "Connecting"
                  : "Not ready"
          }}</span>
        </div>
      </aside>
      <div class="main-shell">
        <header class="topbar">
          <div>
            <span class="breadcrumb">Workspace</span
            ><span class="breadcrumb-separator">/</span
            ><span>{{ viewLabel() }}</span>
          </div>
          <span class="environment-tag"
            >ANGULAR · LEARNING EDITION <span>v0.3</span></span
          >
        </header>
        <main id="main" tabindex="-1">
          <section class="integration-panel" aria-label="Connected services">
            <div class="integration-summary">
              <span class="eyebrow">CONNECTED SERVICES</span>
              @if (integrations(); as services) {
                <span class="integration-mode">{{
                  services.mode === "offline"
                    ? "Offline learning mode"
                    : "Graph + vector search + AI"
                }}</span>
              }
            </div>
            <div class="integration-services" aria-live="polite">
              @if (integrations(); as services) {
                <span
                  class="integration-service"
                  [class.needs-attention]="
                    needsAttention(services.graph.status)
                  "
                  [title]="services.graph.message || ''"
                >
                  <strong>{{
                    services.graph.backend === "neo4j"
                      ? "Neo4j"
                      : "Memory graph"
                  }}</strong>
                  <span>{{ serviceStatus(services.graph.status) }}</span>
                </span>
                <span
                  class="integration-service"
                  [class.needs-attention]="
                    needsAttention(services.vector.status)
                  "
                  [title]="services.vector.message || ''"
                >
                  <strong>{{
                    services.vector.backend === "qdrant"
                      ? "Qdrant"
                      : "Local search"
                  }}</strong>
                  <span>{{ serviceStatus(services.vector.status) }}</span>
                </span>
                <span
                  class="integration-service"
                  [class.needs-attention]="needsAttention(services.llm.status)"
                  [title]="services.llm.message || ''"
                >
                  <strong>{{
                    services.llm.enabled ? "LLM" : "Extractive answers"
                  }}</strong>
                  <span>{{ serviceStatus(services.llm.status) }}</span>
                </span>
              } @else {
                <span class="helper-text">{{
                  refreshing()
                    ? "Checking connections…"
                    : "Connection status unavailable."
                }}</span>
              }
              <button
                type="button"
                class="button quiet small"
                [disabled]="refreshing()"
                (click)="refreshWorkspace()"
              >
                {{ refreshing() ? "Refreshing…" : "Refresh connections" }}
              </button>
            </div>
            @if (integrationError()) {
              <p class="integration-notice" role="status">
                {{ integrationError() }}
              </p>
            } @else if (setupMessage()) {
              <p class="integration-notice" role="status">
                {{ setupMessage() }}
              </p>
            }
          </section>
          @if (error()) {
            <div class="notice error" role="alert">{{ error() }}</div>
          }
          <section [hidden]="view() !== 'impact'">
            @if (graphError()) {
              <div class="notice error" role="alert">{{ graphError() }}</div>
            }
            @if (workspace(); as ws) {
              <app-impact
                [workspace]="ws"
                [analysis]="analysis()"
                (analysisChange)="analysisChanged($event)"
              />
            } @else {
              <div class="panel empty-state">
                <h2>
                  {{
                    refreshing()
                      ? "Loading the dependency graph…"
                      : "The dependency graph is not ready yet."
                  }}
                </h2>
                <p>
                  {{
                    refreshing()
                      ? "Reading the configured graph service."
                      : "Start the configured graph service and initialize its example data, then refresh connections. Knowledge search and document uploads remain available separately."
                  }}
                </p>
              </div>
            }
          </section>
          <section [hidden]="view() !== 'knowledge'">
            @if (sourcesError()) {
              <div class="notice error" role="alert">{{ sourcesError() }}</div>
            }
            <app-knowledge
              [sources]="sources()"
              [integrations]="integrations()"
              (libraryChanged)="documentsChanged()"
            />
          </section>
          <section [hidden]="view() !== 'history'">
            <app-history
              [analyses]="history()"
              (openAnalysis)="openAnalysis($event)"
              (refresh)="loadHistory()"
            />
          </section>
          <footer class="page-footer">
            <span>RegTrace · An open-source learning project</span
            ><span
              >Sample data and simulated changes. Human review records a
              decision, not a compliance certification.</span
            >
          </footer>
        </main>
      </div>
    </div>
  `,
})
export class AppComponent implements OnInit {
  private readonly api = inject(ApiService);
  readonly workspace = signal<Workspace | null>(null);
  readonly sources = signal<Source[]>([]);
  readonly sourcesLoaded = signal(false);
  readonly sourcesError = signal("");
  readonly graphError = signal("");
  readonly integrations = signal<Integrations | null>(null);
  readonly integrationError = signal("");
  readonly refreshing = signal(false);
  readonly history = signal<Analysis[]>([]);
  readonly analysis = signal<Analysis | null>(null);
  readonly error = signal("");
  readonly view = signal<View>("impact");
  readonly navigation: { id: View; label: string; icon: string }[] = [
    { id: "impact", label: "Impact workspace", icon: "◇" },
    { id: "knowledge", label: "Knowledge search", icon: "⌕" },
    { id: "history", label: "Review history", icon: "◷" },
  ];
  viewLabel(): string {
    return this.navigation.find((item) => item.id === this.view())?.label || "";
  }
  async ngOnInit(): Promise<void> {
    await this.refreshWorkspace();
  }
  async refreshWorkspace(): Promise<void> {
    if (this.refreshing()) return;
    this.refreshing.set(true);
    this.error.set("");
    this.graphError.set("");
    this.sourcesError.set("");
    this.integrationError.set("");
    // Sources and uploads have their own API boundary, independent of Neo4j.
    const [services, workspace, , history] = await Promise.allSettled([
      this.api.integrations(),
      this.api.workspace(),
      this.refreshSources(),
      this.api.analyses(),
    ]);
    if (services.status === "fulfilled") this.integrations.set(services.value);
    else {
      this.integrations.set(null);
      this.integrationError.set(errorMessage(services.reason));
    }
    if (workspace.status === "fulfilled") this.workspace.set(workspace.value);
    else {
      this.workspace.set(null);
      this.graphError.set(errorMessage(workspace.reason));
    }
    if (history.status === "fulfilled") this.history.set(history.value);
    else if (!this.error()) this.error.set(errorMessage(history.reason));
    this.refreshing.set(false);
  }
  async refreshSources(): Promise<void> {
    // Apply source results immediately, even while the graph connection is slow.
    try {
      this.sources.set(await this.api.sources());
      this.sourcesLoaded.set(true);
      this.sourcesError.set("");
    } catch (error) {
      this.sources.set([]);
      this.sourcesLoaded.set(false);
      this.sourcesError.set(errorMessage(error));
    }
  }
  async documentsChanged(): Promise<void> {
    // Uploads can finish while the initial graph check is still pending.
    await this.refreshSources();
    void this.refreshWorkspace();
  }
  serviceStatus(status: IntegrationStatus): string {
    return {
      ready: "Ready",
      unavailable: "Unavailable",
      not_initialized: "Needs initialization",
      configured: "Configured",
      disabled: "Disabled",
    }[status];
  }
  needsAttention(status: IntegrationStatus): boolean {
    return status === "unavailable" || status === "not_initialized";
  }
  setupMessage(): string {
    const services = this.integrations();
    if (!services) return "";
    return [services.graph, services.vector, services.llm]
      .filter(
        (service) => this.needsAttention(service.status) && service.message,
      )
      .map((service) => service.message)
      .join(" ");
  }
  show(view: View): void {
    this.view.set(view);
    if (view === "history") void this.loadHistory();
  }
  async loadHistory(): Promise<void> {
    try {
      this.history.set(await this.api.analyses());
    } catch (error) {
      this.error.set(errorMessage(error));
    }
  }
  analysisChanged(analysis: Analysis): void {
    this.analysis.set(analysis);
    void this.loadHistory();
  }
  async openAnalysis(id: string): Promise<void> {
    try {
      this.analysis.set(await this.api.analysis(id));
      this.view.set("impact");
      this.error.set("");
    } catch (error) {
      this.error.set(errorMessage(error));
    }
  }
}

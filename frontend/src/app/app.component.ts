import { Component, OnInit, inject, signal } from "@angular/core";
import { ApiService, errorMessage } from "./api.service";
import { Analysis, Workspace } from "./models";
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
            workspace() ? "Connected" : "Connecting"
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
            >ANGULAR · LEARNING EDITION <span>v0.1</span></span
          >
        </header>
        <main id="main" tabindex="-1">
          @if (error()) {
            <div class="notice error" role="alert">{{ error() }}</div>
          }
          @if (workspace(); as ws) {
            <section [hidden]="view() !== 'impact'">
              <app-impact
                [workspace]="ws"
                [analysis]="analysis()"
                (analysisChange)="analysisChanged($event)"
              />
            </section>
            <section [hidden]="view() !== 'knowledge'">
              <app-knowledge [sources]="ws.sources" />
            </section>
            <section [hidden]="view() !== 'history'">
              <app-history
                [analyses]="history()"
                (openAnalysis)="openAnalysis($event)"
                (refresh)="loadHistory()"
              />
            </section>
          } @else if (!error()) {
            <div class="panel empty-state">
              <h2>Loading your workspace…</h2>
              <p>Reading the source catalogue and dependency graph.</p>
            </div>
          }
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
    try {
      this.workspace.set(await this.api.workspace());
      await this.loadHistory();
    } catch (error) {
      this.error.set(errorMessage(error));
    }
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

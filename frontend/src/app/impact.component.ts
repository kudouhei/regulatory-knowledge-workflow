import {
  Component,
  EventEmitter,
  Input,
  OnChanges,
  Output,
  inject,
  signal,
} from "@angular/core";
import { DatePipe } from "@angular/common";
import { FormsModule } from "@angular/forms";
import { ApiService, errorMessage } from "./api.service";
import {
  Analysis,
  Decision,
  Workspace,
  kindLabel,
  statusClass,
  statusLabel,
} from "./models";
import { GraphComponent } from "./graph.component";

/** This component orchestrates UI actions; Python owns impact and review rules. */
@Component({
  selector: "app-impact",
  standalone: true,
  imports: [FormsModule, DatePipe, GraphComponent],
  template: `
    <div class="page-heading">
      <div>
        <p class="eyebrow">KNOW WHAT NEEDS A SECOND LOOK</p>
        <h1>Make every impact explainable.</h1>
        <p class="page-description">
          Explore a change, follow its dependencies, and record a human
          decision.
        </p>
      </div>
      <div class="sample-tag">
        <span aria-hidden="true">◈</span>Illustrative workspace
      </div>
    </div>
    <section class="scenario-card" aria-labelledby="scenario-heading">
      <div class="scenario-intro">
        <span class="step-label">START HERE</span>
        <h2 id="scenario-heading">What has changed?</h2>
        <p>Run a simulated change against the confirmed dependency graph.</p>
      </div>
      <form class="scenario-form" (ngSubmit)="analyse()">
        <label for="scenario-select">Change scenario</label>
        <div class="scenario-controls">
          <select
            id="scenario-select"
            name="scenario_id"
            [(ngModel)]="scenarioId"
            required
          >
            @for (scenario of workspace.scenarios; track scenario.id) {
              <option [value]="scenario.id">{{ scenario.title }}</option>
            }</select
          ><button
            class="button primary"
            type="submit"
            [disabled]="analysing()"
          >
            {{ analysing() ? "Tracing dependencies…" : "Analyse impact" }}
          </button>
        </div>
        <p class="helper-text">
          {{ selectedScenario?.description }} ({{
            selectedScenario?.from_version
          }}
          → {{ selectedScenario?.to_version }}; simulated.)
        </p>
      </form>
    </section>
    @if (error()) {
      <div class="notice error" role="alert">{{ error() }}</div>
    }
    <div class="summary-grid" aria-live="polite">
      @for (card of summary; track card.label) {
        <div class="summary-card">
          <span [class]="'summary-value ' + card.className">{{
            card.value
          }}</span
          ><span class="summary-label">{{ card.label }}</span>
        </div>
      }
    </div>
    <app-graph
      [workspace]="workspace"
      [analysis]="analysis"
      [selectedNode]="selectedNode"
      (selectedNodeChange)="selectedNode = $event"
    />
    <section class="panel findings-panel" aria-labelledby="findings-heading">
      <div class="panel-heading">
        <div>
          <p class="eyebrow">FROM CONNECTIONS TO ACTIONS</p>
          <h2 id="findings-heading">Why is it affected?</h2>
        </div>
        @if (analysis) {
          <a class="button secondary small" [href]="api.exportURL(analysis.id)"
            >Export JSON</a
          >
        }
      </div>
      @if (analysis; as plan) {
        <div class="findings-meta">
          <span [class]="'badge ' + statusClass(plan.status)">{{
            statusLabel(plan.status)
          }}</span
          ><span>{{ plan.title }}</span
          ><span>· {{ plan.created_at | date: "medium" }}</span>
        </div>
        @for (warning of plan.warnings; track warning) {
          <div class="notice inline">{{ warning }}</div>
        }
        @for (finding of plan.findings; track finding.node_id) {
          <article class="finding">
            <div class="finding-title">
              <span class="kind-icon" aria-hidden="true">◇</span>
              <div>
                <h3>{{ finding.label }}</h3>
                <div class="finding-kind">{{ kindLabel(finding.kind) }}</div>
              </div>
            </div>
            <div>
              <p class="finding-reason">{{ finding.reason }}</p>
              @for (path of finding.paths; track $index) {
                <div class="impact-path" aria-label="Impact path">
                  @for (id of path.node_ids; track $index; let last = $last) {
                    <button
                      class="path-node"
                      type="button"
                      (click)="selectedNode = id"
                    >
                      {{ nodeLabel(id) }}
                    </button>
                    @if (!last) {
                      <span class="path-arrow" aria-hidden="true">›</span>
                    }
                  }
                </div>
                <p class="path-explanation">{{ path.explanation }}</p>
              }
              <div class="finding-action">
                <strong>Next action:</strong> {{ finding.action }}
              </div>
            </div>
          </article>
        } @empty {
          <div class="empty-state">
            <h3>No downstream impacts found.</h3>
            <p>This only describes the recorded, confirmed relationships.</p>
          </div>
        }
        <div class="unaffected-note">
          <strong>Outside this impact scope:</strong> {{ unaffectedLabels
          }}<br />Not reached in this graph does not mean proven unaffected in
          the real world.
        </div>
      } @else {
        <div class="empty-state">
          <span class="empty-icon" aria-hidden="true">⌁</span>
          <h3>Choose a change to begin.</h3>
          <p>
            The analysis will show affected items, the path that explains each
            impact, and the next action to review.
          </p>
        </div>
      }
    </section>
    @if (analysis; as plan) {
      <section class="panel review-panel" aria-labelledby="review-heading">
        <div class="panel-heading">
          <div>
            <p class="eyebrow">THE HUMAN CHECKPOINT</p>
            <h2 id="review-heading">Review the impact plan</h2>
          </div>
          <span [class]="'badge ' + statusClass(plan.status)">{{
            statusLabel(plan.status)
          }}</span>
        </div>
        @if (plan.review; as review) {
          <div class="review-record">
            <div class="reviewer-line">
              {{ review.reviewer }} · {{ statusLabel(review.decision) }}
            </div>
            <p>{{ review.rationale }}</p>
            <span class="meta"
              >Recorded {{ review.reviewed_at | date: "medium" }}. The decision
              applies to this impact plan and graph revision.</span
            >
          </div>
        } @else {
          <form
            #reviewForm="ngForm"
            class="review-form"
            (ngSubmit)="reviewForm.valid && saveReview()"
          >
            <p class="review-intro">
              Check the paths and proposed actions before accepting this impact
              plan. Approval records your review; it does not mark controls
              effective or certify legal compliance.
            </p>
            <div class="review-fields">
              <div>
                <label for="reviewer-input">Reviewer name</label
                ><input
                  id="reviewer-input"
                  name="reviewer"
                  [(ngModel)]="reviewer"
                  placeholder="Your name"
                  autocomplete="name"
                  minlength="2"
                  maxlength="100"
                  required
                />
                <p class="helper-text">
                  Self-declared identity in this local demo.
                </p>
              </div>
              <div>
                <label for="rationale-input">Decision rationale</label
                ><textarea
                  id="rationale-input"
                  name="rationale"
                  [(ngModel)]="rationale"
                  placeholder="What did you check, and why is this plan acceptable or incomplete?"
                  minlength="10"
                  maxlength="2000"
                  required
                ></textarea>
              </div>
            </div>
            @if (reviewError()) {
              <p class="review-error" role="alert">{{ reviewError() }}</p>
            }
            <div class="review-actions">
              <button
                class="button primary"
                type="submit"
                [disabled]="reviewing() || plan.warnings.length > 0"
                (click)="decision = 'APPROVED'"
              >
                {{
                  reviewing() ? "Saving decision…" : "Approve impact plan"
                }}</button
              ><button
                class="button reject"
                type="submit"
                [disabled]="reviewing()"
                (click)="decision = 'REJECTED'"
              >
                Reject plan</button
              ><span class="helper-text"
                >This decision is saved and cannot be overwritten.</span
              >
            </div>
          </form>
        }
      </section>
    }
  `,
})
export class ImpactComponent implements OnChanges {
  @Input({ required: true }) workspace!: Workspace;
  @Input() analysis: Analysis | null = null;
  @Output() analysisChange = new EventEmitter<Analysis>();
  readonly api = inject(ApiService);
  readonly kindLabel = kindLabel;
  readonly statusClass = statusClass;
  readonly statusLabel = statusLabel;
  readonly analysing = signal(false);
  readonly reviewing = signal(false);
  readonly error = signal("");
  readonly reviewError = signal("");
  scenarioId = "";
  selectedNode: string | null = null;
  reviewer = "";
  rationale = "";
  decision: Decision = "APPROVED";
  get selectedScenario() {
    return this.workspace.scenarios.find(
      (scenario) => scenario.id === this.scenarioId,
    );
  }
  get graph() {
    return this.analysis?.graph_snapshot || this.workspace;
  }
  nodeLabel(id: string): string {
    return this.graph.nodes.find((node) => node.id === id)?.label || id;
  }
  get unaffectedLabels(): string {
    return (
      this.analysis?.unaffected_node_ids
        .map((id) => this.nodeLabel(id))
        .join(" · ") || "No other nodes in this sample graph."
    );
  }
  get summary(): {
    value: string | number;
    label: string;
    className: string;
  }[] {
    return this.analysis
      ? [
          {
            value: this.analysis.changed_node_ids.length,
            label: "Changed inputs",
            className: "teal",
          },
          {
            value: this.analysis.findings.filter(
              (finding) => finding.kind === "control",
            ).length,
            label: "Controls to review",
            className: "",
          },
          {
            value: this.analysis.findings.filter(
              (finding) => finding.kind === "evidence",
            ).length,
            label: "Evidence to reassess",
            className: "",
          },
          {
            value: statusLabel(this.analysis.status),
            label: "Impact plan decision",
            className: "amber",
          },
        ]
      : [
          {
            value: this.workspace.nodes.filter((node) => node.kind === "system")
              .length,
            label: "Reference AI systems",
            className: "",
          },
          {
            value: this.workspace.nodes.filter(
              (node) => node.kind === "control",
            ).length,
            label: "Explicit controls",
            className: "",
          },
          {
            value: this.workspace.scenarios.length,
            label: "Change scenarios",
            className: "teal",
          },
          {
            value: "Human review",
            label: "Before accepting a plan",
            className: "amber",
          },
        ];
  }
  ngOnChanges(): void {
    this.scenarioId =
      this.analysis?.scenario_id ||
      this.scenarioId ||
      this.workspace.scenarios[0]?.id ||
      "";
    this.selectedNode = null;
    this.rationale = "";
    this.reviewError.set("");
  }
  async analyse(): Promise<void> {
    if (this.analysing() || !this.scenarioId) return;
    this.analysing.set(true);
    this.error.set("");
    try {
      const result = await this.api.analyse(this.scenarioId);
      this.analysisChange.emit(result);
    } catch (error) {
      this.error.set(errorMessage(error));
    } finally {
      this.analysing.set(false);
    }
  }
  async saveReview(): Promise<void> {
    if (!this.analysis || this.reviewing()) return;
    this.reviewing.set(true);
    this.reviewError.set("");
    try {
      const result = await this.api.review(
        this.analysis.id,
        this.decision,
        this.reviewer.trim(),
        this.rationale.trim(),
        this.analysis.graph_revision,
      );
      this.analysisChange.emit(result);
    } catch (error) {
      this.reviewError.set(errorMessage(error));
    } finally {
      this.reviewing.set(false);
    }
  }
}

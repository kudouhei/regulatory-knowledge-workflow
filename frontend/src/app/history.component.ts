import { Component, EventEmitter, Input, Output } from "@angular/core";
import { DatePipe } from "@angular/common";
import { Analysis, statusClass, statusLabel } from "./models";

@Component({
  selector: "app-history",
  standalone: true,
  imports: [DatePipe],
  template: `
    <div class="page-heading">
      <div>
        <p class="eyebrow">A RECORD YOU CAN FOLLOW</p>
        <h1>Decisions, with their context.</h1>
        <p class="page-description">
          Saved analyses retain their graph revision, impact paths and reviewer
          rationale.
        </p>
      </div>
      <button class="button secondary" type="button" (click)="refresh.emit()">
        Refresh history
      </button>
    </div>
    <section class="history-list" aria-live="polite">
      @for (item of analyses; track item.id) {
        <article class="panel history-item">
          <div>
            <h3>{{ item.title }}</h3>
            <div class="meta">
              {{ item.created_at | date: "medium" }} ·
              {{ item.findings.length }} affected items · Revision
              {{ item.graph_revision.slice(0, 12) }}
              @if (item.review) {
                <br />Reviewed by {{ item.review.reviewer }}
              }
            </div>
          </div>
          <div class="history-action">
            <span [class]="'badge ' + statusClass(item.status)">{{
              statusLabel(item.status)
            }}</span
            ><button
              type="button"
              class="button secondary small"
              (click)="openAnalysis.emit(item.id)"
            >
              Open analysis
            </button>
          </div>
        </article>
      } @empty {
        <div class="panel empty-state">
          <span class="empty-icon" aria-hidden="true">◷</span>
          <h3>Your decisions will appear here.</h3>
          <p>
            Run an impact analysis in the workspace, then review the proposed
            plan.
          </p>
        </div>
      }
    </section>
  `,
})
export class HistoryComponent {
  @Input({ required: true }) analyses: Analysis[] = [];
  @Output() openAnalysis = new EventEmitter<string>();
  @Output() refresh = new EventEmitter<void>();
  readonly statusClass = statusClass;
  readonly statusLabel = statusLabel;
}

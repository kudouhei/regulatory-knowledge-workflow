import {
  Component,
  EventEmitter,
  Input,
  Output,
  inject,
  signal,
} from "@angular/core";
import { FormsModule } from "@angular/forms";
import { ApiService, errorMessage } from "./api.service";
import { Integrations, SearchResult, Source, sourceURL } from "./models";
import { DocumentLibraryComponent } from "./document-library.component";

@Component({
  selector: "app-knowledge",
  standalone: true,
  imports: [FormsModule, DocumentLibraryComponent],
  template: `
    <div class="page-heading">
      <div>
        <p class="eyebrow">BEGIN WITH THE SOURCE</p>
        <h1>Find the basis for an answer.</h1>
        <p class="page-description">
          Ask questions using public summaries, sample policies and your
          uploaded documents.
        </p>
      </div>
    </div>
    <app-document-library (libraryChanged)="documentsChanged()" />
    <section class="panel search-panel" aria-label="Knowledge search">
      <div class="search-mode">
        <span class="status-dot" aria-hidden="true"></span>{{ searchMode() }}
      </div>
      @if (configurationLabel()) {
        <p class="search-configuration">{{ configurationLabel() }}</p>
      }
      <form #searchForm="ngForm" (ngSubmit)="searchForm.valid && search()">
        <label for="question-input">What would you like to understand?</label>
        <div class="search-controls">
          <input
            id="question-input"
            name="question"
            type="search"
            [(ngModel)]="question"
            placeholder="How should an answer cite its sources?"
            minlength="3"
            maxlength="1000"
            required
            autocomplete="off"
          /><button class="button primary" type="submit" [disabled]="busy()">
            {{ busy() ? "Retrieving and answering…" : "Search sources" }}
          </button>
        </div>
      </form>
      <div class="suggestions" aria-label="Example questions">
        @for (example of examples; track example.title) {
          <button type="button" (click)="question = example.question; search()">
            {{ example.title }}
          </button>
        }
      </div>
      <p class="helper-text">
        Inspect the supporting passages below each answer. AI-generated text
        requires human judgment and does not approve a compliance decision.
      </p>
    </section>
    @if (error()) {
      <div class="notice error" role="alert">{{ error() }}</div>
    }
    <section class="search-results" aria-live="polite">
      @if (result(); as answer) {
        <div class="answer-card">
          <p class="eyebrow">
            {{
              answer.abstained
                ? "NO SUPPORTED ANSWER"
                : answer.mode === "rag"
                  ? "AI ANSWER WITH SOURCE REFERENCES"
                  : "RETRIEVED SOURCE RESULT"
            }}
          </p>
          <h2>
            {{
              answer.abstained
                ? "The available sources cannot support this answer."
                : answer.mode === "rag"
                  ? "A sourced draft answer"
                  : "What the matched sources say"
            }}
          </h2>
          <p>{{ answer.answer }}</p>
          @if (answer.generation?.model || answer.retrieval?.embedding_model) {
            <div class="answer-models">
              @if (answer.generation?.enabled) {
                <span>Answer model: {{ answer.generation?.model }}</span>
              }
              @if (answer.retrieval?.embedding_model) {
                <span>Embedding: {{ answer.retrieval?.embedding_model }}</span>
              }
              @if (answer.generation?.cited_passage_ids?.length) {
                <span
                  >Cited passages:
                  {{ answer.generation?.cited_passage_ids?.join(", ") }}</span
                >
              }
            </div>
          }
          <p class="helper-text">{{ answer.message }}</p>
        </div>
        <div class="citation-list">
          @if (answer.citations.length) {
            <h2>Retrieved passages</h2>
          }
          @for (citation of answer.citations; track citation.id) {
            <article class="citation-card">
              <div class="citation-topline">
                <h3>{{ citation.title }}</h3>
                <span class="badge">{{
                  citation.source_kind.replaceAll("_", " ")
                }}</span>
                @if (answer.mode === "rag") {
                  <span class="badge">{{
                    answer.generation?.cited_passage_ids?.includes(citation.id)
                      ? "Used in answer"
                      : "Retrieved context"
                  }}</span>
                }
              </div>
              <blockquote>{{ citation.text }}</blockquote>
              <div class="citation-footer">
                <span>{{ citation.section }}</span
                ><span>Version {{ citation.version }}</span
                ><span>{{ citation.id }}</span>
                @if (sourceURL(citation.url); as url) {
                  <a [href]="url" target="_blank" rel="noopener noreferrer"
                    >Original source ↗</a
                  >
                }
              </div>
            </article>
          }
        </div>
      }
    </section>
    <section class="panel source-library" aria-labelledby="sources-heading">
      <div class="panel-heading">
        <div>
          <p class="eyebrow">CURATED, VERSIONED CONTEXT</p>
          <h2 id="sources-heading">Source library</h2>
        </div>
        <span class="meta">{{ sources.length }} sources</span>
      </div>
      <div class="source-list">
        @for (source of sources; track source.id) {
          <article class="source-item">
            <div class="source-title-row">
              <h3>
                @if (sourceURL(source.url); as url) {
                  <a [href]="url" target="_blank" rel="noopener noreferrer"
                    >{{ source.title }} ↗</a
                  >
                } @else {
                  {{ source.title }}
                }
              </h3>
              <span
                class="badge"
                [class.source]="source.kind === 'official_context'"
                [class.internal]="source.kind === 'synthetic_internal_policy'"
                >{{
                  source.kind === "official_context"
                    ? "Public source summary"
                    : source.kind === "uploaded_document"
                      ? "Uploaded document"
                      : "Illustrative internal policy"
                }}</span
              >
            </div>
            <p>{{ source.description }}</p>
            <div class="source-version">
              {{ source.version }} · {{ source.kind.replaceAll("_", " ") }}
            </div>
          </article>
        }
      </div>
    </section>
  `,
})
export class KnowledgeComponent {
  @Input({ required: true }) sources: Source[] = [];
  @Input() integrations: Integrations | null = null;
  @Output() libraryChanged = new EventEmitter<void>();
  private readonly api = inject(ApiService);
  readonly sourceURL = sourceURL;
  readonly busy = signal(false);
  readonly error = signal("");
  readonly result = signal<SearchResult | null>(null);
  question = "";
  readonly examples = [
    {
      title: "Citation requirements",
      question: "How should an answer cite its sources?",
    },
    { title: "Human review", question: "What requires human review?" },
    {
      title: "CSSF AI review",
      question: "What does the CSSF AI review cover?",
    },
  ];
  documentsChanged(): void {
    // An answer based on a removed document should not remain as the current result.
    this.result.set(null);
    this.libraryChanged.emit();
  }
  searchMode(): string {
    if (!this.integrations)
      return "Knowledge search · connection status unavailable";
    const vector = this.integrations.vector.backend === "qdrant";
    if (vector && this.integrations.llm.enabled)
      return "Semantic source retrieval + LLM answer";
    if (vector) return "Semantic source retrieval · extractive answer";
    return "Local source search · extractive answer";
  }
  configurationLabel(): string {
    if (!this.integrations) return "";
    return [
      this.integrations.vector.embedding_model
        ? `Embedding: ${this.integrations.vector.embedding_model}`
        : "",
      this.integrations.llm.enabled && this.integrations.llm.model
        ? `Answer model: ${this.integrations.llm.model}`
        : "",
    ]
      .filter(Boolean)
      .join(" · ");
  }
  async search(): Promise<void> {
    if (this.busy() || this.question.trim().length < 3) return;
    this.busy.set(true);
    this.error.set("");
    try {
      this.result.set(await this.api.search(this.question.trim()));
    } catch (error) {
      this.error.set(errorMessage(error));
    } finally {
      this.busy.set(false);
    }
  }
}

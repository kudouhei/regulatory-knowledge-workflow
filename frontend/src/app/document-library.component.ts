import {
  Component,
  EventEmitter,
  OnInit,
  Output,
  inject,
  signal,
} from "@angular/core";
import { DatePipe } from "@angular/common";
import { ApiService, errorMessage } from "./api.service";
import { DocumentDetail, DocumentIndexing, DocumentSummary } from "./models";

/** Uploads create searchable source material, not unreviewed graph dependencies. */
@Component({
  selector: "app-document-library",
  standalone: true,
  imports: [DatePipe],
  template: `
    <section class="panel document-library" aria-labelledby="documents-heading">
      <div class="panel-heading">
        <div>
          <p class="eyebrow">BRING YOUR OWN SOURCES</p>
          <h2 id="documents-heading">Upload PDF or Word documents</h2>
        </div>
        <span class="meta">{{ documents().length }} uploaded</span>
      </div>

      <div class="document-upload-body">
        <form
          class="document-upload-form"
          (submit)="upload($event, documentInput)"
        >
          <div class="document-file-field">
            <label for="document-file">Choose a document</label>
            <input
              #documentInput
              id="document-file"
              type="file"
              accept=".pdf,.docx"
              [disabled]="busy()"
              (change)="selectFile($event)"
              aria-describedby="document-file-help"
            />
            <p id="document-file-help" class="helper-text">
              PDF with selectable text or Word .docx. Maximum 10 MiB per file.
              Scanned pages require OCR; older .doc files are not supported.
            </p>
          </div>
          <button
            type="submit"
            class="button primary"
            [disabled]="busy() || !selectedFile()"
          >
            {{
              uploading()
                ? "Uploading, parsing and indexing…"
                : "Upload and parse"
            }}
          </button>
        </form>
        @if (selectedFile(); as file) {
          <p class="selected-document">
            {{ file.name }} · {{ sizeLabel(file.size) }}
          </p>
        }
        <p class="helper-text">
          Parsed text becomes a source for search and answers. Graph
          dependencies still require explicit mapping.
        </p>
        @if (error()) {
          <div class="notice error document-notice" role="alert">
            {{ error() }}
          </div>
        }
        @if (message()) {
          <p class="document-message" role="status">{{ message() }}</p>
        }
        @if (indexing(); as index) {
          <div
            class="document-index-status"
            [class.needs-attention]="index.status !== 'ready'"
            aria-live="polite"
          >
            <div>
              <strong>{{
                index.status === "ready"
                  ? "Search index ready"
                  : index.status === "pending"
                    ? "Indexing pending"
                    : "Index needs attention"
              }}</strong>
              <p>{{ index.message }}</p>
            </div>
            @if (index.status !== "ready") {
              <button
                type="button"
                class="button secondary small"
                [disabled]="busy()"
                (click)="reindex()"
              >
                {{ reindexing() ? "Building index…" : "Retry indexing" }}
              </button>
            }
          </div>
        }
      </div>

      <div class="document-list" aria-live="polite">
        @if (loading()) {
          <p class="loading-message">Loading uploaded documents…</p>
        }
        @for (document of documents(); track document.id) {
          <article class="document-item">
            <div class="document-item-main">
              <h3>{{ document.filename }}</h3>
              <p class="document-metadata">
                {{ sizeLabel(document.size_bytes) }} ·
                {{ document.chunk_count }} passages ·
                {{ document.characters }} characters
                @if (document.pages !== null) {
                  · {{ document.pages }} pages
                } @else {
                  · {{ document.paragraphs }} paragraphs
                }
              </p>
              <p class="document-metadata">
                Uploaded {{ document.uploaded_at | date: "medium" }}
              </p>
              @for (warning of document.warnings; track warning) {
                <p class="document-warning">{{ warning }}</p>
              }
            </div>
            <div class="document-actions">
              <button
                type="button"
                class="button secondary small"
                [disabled]="busy()"
                (click)="previewDocument(document.id)"
              >
                Preview text
              </button>
              <a
                class="button quiet small"
                [href]="api.documentFileURL(document.id)"
                >Download original</a
              >
              @if (confirmRemove() === document.id) {
                <span class="document-remove-confirm">Remove this source?</span>
                <button
                  type="button"
                  class="button reject small"
                  [disabled]="busy()"
                  (click)="remove(document)"
                >
                  Confirm removal
                </button>
                <button
                  type="button"
                  class="button quiet small"
                  [disabled]="busy()"
                  (click)="confirmRemove.set(null)"
                >
                  Keep document
                </button>
              } @else {
                <button
                  type="button"
                  class="button quiet small"
                  [disabled]="busy()"
                  (click)="confirmRemove.set(document.id)"
                >
                  Remove
                </button>
              }
            </div>
          </article>
        } @empty {
          @if (!loading()) {
            <p class="document-empty">
              No uploaded documents yet. Add a PDF or .docx to extend the source
              library.
            </p>
          }
        }
      </div>

      @if (preview(); as detail) {
        <section
          class="document-preview"
          aria-labelledby="document-preview-heading"
        >
          <div class="document-preview-heading">
            <div>
              <p class="eyebrow">EXTRACTED TEXT</p>
              <h3 id="document-preview-heading">
                {{ detail.document.filename }}
              </h3>
            </div>
            <button
              type="button"
              class="button quiet small"
              (click)="preview.set(null)"
            >
              Close preview
            </button>
          </div>
          <p class="helper-text">
            {{ detail.chunks.length }} passages. Locations refer to PDF pages or
            Word paragraphs and tables.
          </p>
          @for (
            chunk of detail.chunks.slice(0, previewLimit());
            track chunk.id
          ) {
            <article class="document-chunk">
              <div class="document-chunk-location">
                {{ chunk.section }} · {{ chunk.id }}
              </div>
              <p>{{ chunk.text }}</p>
            </article>
          }
          @if (detail.chunks.length > previewLimit()) {
            <button
              type="button"
              class="button secondary small"
              (click)="previewLimit.set(previewLimit() + 20)"
            >
              Show more passages
            </button>
          }
        </section>
      }
    </section>
  `,
})
export class DocumentLibraryComponent implements OnInit {
  @Output() libraryChanged = new EventEmitter<void>();
  readonly api = inject(ApiService);
  readonly documents = signal<DocumentSummary[]>([]);
  readonly indexing = signal<DocumentIndexing | null>(null);
  readonly selectedFile = signal<File | null>(null);
  readonly loading = signal(false);
  readonly uploading = signal(false);
  readonly reindexing = signal(false);
  readonly operating = signal(false);
  readonly error = signal("");
  readonly message = signal("");
  readonly confirmRemove = signal<string | null>(null);
  readonly preview = signal<DocumentDetail | null>(null);
  readonly previewLimit = signal(20);
  busy(): boolean {
    return (
      this.loading() ||
      this.uploading() ||
      this.reindexing() ||
      this.operating()
    );
  }
  async ngOnInit(): Promise<void> {
    await this.loadDocuments();
  }
  sizeLabel(bytes: number): string {
    return bytes >= 1024 * 1024
      ? (bytes / (1024 * 1024)).toFixed(1) + " MiB"
      : Math.max(1, Math.round(bytes / 1024)) + " KiB";
  }
  selectFile(event: Event): void {
    this.error.set("");
    this.message.set("");
    const file = (event.target as HTMLInputElement).files?.[0] || null;
    this.selectedFile.set(null);
    if (!file) return;
    if (!/\.(pdf|docx)$/i.test(file.name)) {
      this.error.set("Choose a PDF or Word .docx file.");
      return;
    }
    if (!file.size || file.size > 10 * 1024 * 1024) {
      this.error.set("Choose a non-empty document no larger than 10 MiB.");
      return;
    }
    this.selectedFile.set(file);
  }
  async loadDocuments(): Promise<void> {
    this.loading.set(true);
    try {
      const library = await this.api.documents();
      this.documents.set(library.documents);
      this.indexing.set(library.indexing);
    } catch (error) {
      this.error.set(errorMessage(error));
    } finally {
      this.loading.set(false);
    }
  }
  async upload(event: Event, input: HTMLInputElement): Promise<void> {
    event.preventDefault();
    const file = this.selectedFile();
    if (!file || this.busy()) return;
    this.uploading.set(true);
    this.error.set("");
    this.message.set("");
    try {
      const result = await this.api.uploadDocument(file);
      this.indexing.set(result.indexing);
      this.message.set(
        result.duplicate
          ? "This document is already in the library. Its existing parsed source was retained."
          : `${result.document.filename} was parsed into ${result.document.chunk_count} passages.`,
      );
      this.selectedFile.set(null);
      input.value = ""; // A file input can only be cleared, never populated by application code.
      await this.loadDocuments();
      this.libraryChanged.emit();
    } catch (error) {
      this.error.set(errorMessage(error));
    } finally {
      this.uploading.set(false);
    }
  }
  async reindex(): Promise<void> {
    if (this.busy()) return;
    this.reindexing.set(true);
    this.error.set("");
    this.message.set("");
    try {
      this.indexing.set(await this.api.reindexDocuments());
      await this.loadDocuments();
      this.libraryChanged.emit();
    } catch (error) {
      this.error.set(errorMessage(error));
    } finally {
      this.reindexing.set(false);
    }
  }
  async previewDocument(id: string): Promise<void> {
    if (this.busy()) return;
    this.operating.set(true);
    this.error.set("");
    try {
      this.preview.set(await this.api.document(id));
      this.previewLimit.set(20);
    } catch (error) {
      this.error.set(errorMessage(error));
    } finally {
      this.operating.set(false);
    }
  }
  async remove(document: DocumentSummary): Promise<void> {
    if (this.busy()) return;
    this.operating.set(true);
    this.error.set("");
    this.message.set("");
    try {
      const result = await this.api.removeDocument(document.id);
      this.indexing.set(result.indexing);
      this.confirmRemove.set(null);
      if (this.preview()?.document.id === document.id) this.preview.set(null);
      this.message.set(
        `${document.filename} was removed from the active source library.`,
      );
      await this.loadDocuments();
      this.libraryChanged.emit();
    } catch (error) {
      this.error.set(errorMessage(error));
    } finally {
      this.operating.set(false);
    }
  }
}

import {
  Component,
  EventEmitter,
  Input,
  OnChanges,
  Output,
} from "@angular/core";
import {
  Analysis,
  GraphNode,
  GraphEdge,
  Workspace,
  kindLabel,
  sourceURL,
} from "./models";

interface NodePosition {
  node: GraphNode;
  x: number;
  y: number;
  changed: boolean;
  affected: boolean;
  faded: boolean;
}
interface EdgePosition {
  edge: GraphEdge;
  path: string;
  highlighted: boolean;
  faded: boolean;
}

/** Graph rendering has no traversal authority: it displays the paths from Python. */
@Component({
  selector: "app-graph",
  standalone: true,
  template: `
    <div class="graph-layout">
      <section class="panel graph-panel" aria-labelledby="graph-heading">
        <div class="panel-heading">
          <div>
            <p class="eyebrow">EXPLICIT DEPENDENCIES</p>
            <h2 id="graph-heading">The knowledge graph</h2>
          </div>
          <button
            class="button quiet small"
            type="button"
            (click)="select(null)"
          >
            Clear selection
          </button>
        </div>
        <div class="graph-legend">
          <span><i class="legend-swatch changed"></i>Changed</span
          ><span><i class="legend-swatch affected"></i>Affected</span
          ><span><i class="legend-swatch neutral"></i>Unchanged</span
          ><span class="graph-instruction">Select any node to inspect it</span>
        </div>
        <div class="graph-viewport" aria-label="Dependency graph">
          <svg
            class="angular-graph"
            width="800"
            [attr.height]="height"
            [attr.viewBox]="'0 0 800 ' + height"
            role="group"
            aria-label="Dependency nodes and impact paths"
          >
            <defs>
              <marker
                id="neutral-arrow"
                markerWidth="7"
                markerHeight="7"
                refX="6"
                refY="3.5"
                orient="auto"
              >
                <path d="M0 0 L7 3.5 L0 7" fill="none" stroke="#b9cbd5" />
              </marker>
              <marker
                id="highlight-arrow"
                markerWidth="7"
                markerHeight="7"
                refX="6"
                refY="3.5"
                orient="auto"
              >
                <path d="M0 0 L7 3.5 L0 7" fill="none" stroke="#245ab7" />
              </marker>
            </defs>
            @for (column of columns; track column.title; let index = $index) {
              <text
                class="graph-column-label"
                [attr.x]="15 + index * 159"
                y="33"
              >
                {{ column.title }}
              </text>
            }
            @for (item of renderedEdges; track item.edge.id) {
              <path
                class="graph-edge"
                [class.highlight]="item.highlighted"
                [class.faded]="item.faded"
                [attr.d]="item.path"
                [attr.marker-end]="
                  item.highlighted
                    ? 'url(#highlight-arrow)'
                    : 'url(#neutral-arrow)'
                "
              >
                <title>{{ item.edge.rationale }}</title>
              </path>
            }
            @for (item of renderedNodes; track item.node.id) {
              <g
                class="svg-node"
                [class.changed]="item.changed"
                [class.affected]="item.affected && !item.changed"
                [class.selected]="selectedNode === item.node.id"
                [class.faded]="item.faded"
                [attr.transform]="'translate(' + item.x + ',' + item.y + ')'"
                role="button"
                tabindex="0"
                [attr.aria-label]="
                  'Inspect ' +
                  kindLabel(item.node.kind) +
                  ': ' +
                  item.node.label
                "
                [attr.aria-pressed]="selectedNode === item.node.id"
                (click)="select(item.node.id)"
                (keydown.enter)="select(item.node.id)"
                (keydown.space)="$event.preventDefault(); select(item.node.id)"
              >
                <title>{{ item.node.label }}</title>
                <rect class="svg-node-box" width="130" height="62" rx="7" />
                <text class="svg-node-kind" x="10" y="20">
                  {{ kindLabel(item.node.kind) }}
                </text>
                <text class="svg-node-label" x="10" y="43">
                  {{ shortLabel(item.node.label) }}
                </text>
              </g>
            }
          </svg>
        </div>
        <div class="graph-footnote">
          <span
            >{{ renderedNodes.length }} nodes ·
            {{ renderedEdges.length }} confirmed relationships</span
          ><span
            >Revision
            {{
              (analysis?.graph_revision || workspace.revision).slice(0, 12)
            }}</span
          >
        </div>
      </section>
      <aside class="panel inspector-panel" aria-labelledby="inspector-heading">
        <div class="panel-heading">
          <div>
            <p class="eyebrow">FOLLOW THE REASONING</p>
            <h2 id="inspector-heading">Node inspector</h2>
          </div>
        </div>
        <div class="inspector-body">
          @if (selected; as node) {
            <span class="badge">{{ kindLabel(node.kind) }}</span>
            <h3>{{ node.label }}</h3>
            <p class="description">{{ node.description }}</p>
            <dl class="detail-list">
              <div>
                <dt>Owner</dt>
                <dd>{{ node.owner }}</dd>
              </div>
              <div>
                <dt>Version</dt>
                <dd>{{ node.version }}</dd>
              </div>
              <div>
                <dt>Node ID</dt>
                <dd>{{ node.id }}</dd>
              </div>
            </dl>
            @if (sourceURL(node.source_url); as url) {
              <a
                class="inspector-link"
                [href]="url"
                target="_blank"
                rel="noopener noreferrer"
                >Open source ↗</a
              >
            }
            @if (node.provenance) {
              <p class="helper-text">{{ node.provenance }}</p>
            }
            @if (selectedAction) {
              <div class="finding-action">
                <strong>Next action</strong><br />{{ selectedAction }}
              </div>
            }
            <div class="dependency-heading">Direct relationships</div>
            @for (edge of selectedEdges; track edge.id) {
              <div class="dependency-item">
                <strong
                  >{{ edge.relation.replaceAll("_", " ")
                  }}{{ edge.verified ? "" : " · unconfirmed" }}</strong
                ><button
                  type="button"
                  (click)="
                    select(edge.source === node.id ? edge.target : edge.source)
                  "
                >
                  {{
                    nodeLabel(
                      edge.source === node.id ? edge.target : edge.source
                    )
                  }}
                </button>
                <div>{{ edge.rationale }}</div>
              </div>
            } @empty {
              <p class="helper-text">No direct relationships recorded.</p>
            }
          } @else {
            <div class="empty-inspector">
              <span class="empty-icon" aria-hidden="true">◇</span>
              <h3>Nothing hidden behind a score.</h3>
              <p>
                Select a node to see its purpose, owner and direct dependencies.
                Run a change to reveal the exact impact paths.
              </p>
            </div>
          }
        </div>
      </aside>
    </div>
  `,
})
export class GraphComponent implements OnChanges {
  @Input({ required: true }) workspace!: Workspace;
  @Input() analysis: Analysis | null = null;
  @Input() selectedNode: string | null = null;
  @Output() selectedNodeChange = new EventEmitter<string | null>();
  readonly kindLabel = kindLabel;
  readonly sourceURL = sourceURL;
  readonly columns = [
    { title: "Sources & inputs", kinds: ["source", "model", "prompt"] },
    { title: "Requirements", kinds: ["requirement"] },
    { title: "Controls", kinds: ["control"] },
    { title: "AI systems", kinds: ["system"] },
    { title: "Evidence", kinds: ["evidence"] },
  ];
  renderedNodes: NodePosition[] = [];
  renderedEdges: EdgePosition[] = [];
  height = 330;
  get graph() {
    return this.analysis?.graph_snapshot || this.workspace;
  }
  get selected(): GraphNode | undefined {
    return this.graph.nodes.find((node) => node.id === this.selectedNode);
  }
  get selectedEdges(): GraphEdge[] {
    return this.graph.edges.filter(
      (edge) =>
        edge.source === this.selectedNode || edge.target === this.selectedNode,
    );
  }
  get selectedAction(): string | undefined {
    return this.analysis?.findings.find(
      (finding) => finding.node_id === this.selectedNode,
    )?.action;
  }
  nodeLabel(id: string): string {
    return this.graph.nodes.find((node) => node.id === id)?.label || id;
  }
  shortLabel(value: string): string {
    return value.length > 18 ? value.slice(0, 17) + "…" : value;
  }
  select(id: string | null): void {
    this.selectedNodeChange.emit(id);
  }
  ngOnChanges(): void {
    const groups = this.columns.map((column) =>
      this.graph.nodes.filter((node) => column.kinds.includes(node.kind)),
    );
    this.height = Math.max(
      330,
      Math.max(...groups.map((group) => group.length)) * 88 + 75,
    );
    const positions = new Map<string, { x: number; y: number }>();
    groups.forEach((nodes, column) =>
      nodes.forEach((node, row) =>
        positions.set(node.id, { x: 15 + column * 159, y: 62 + row * 88 }),
      ),
    );
    const changed = new Set(this.analysis?.changed_node_ids || []);
    const affected = new Set(
      this.analysis?.findings.map((finding) => finding.node_id) || [],
    );
    const allPaths =
      this.analysis?.findings.flatMap((finding) => finding.paths) || [];
    const paths = this.selectedNode
      ? allPaths.filter((path) => path.node_ids.includes(this.selectedNode!))
      : allPaths;
    const activeEdges = new Set(paths.flatMap((path) => path.edge_ids));
    const activeNodes = new Set(paths.flatMap((path) => path.node_ids));
    if (this.selectedNode && !paths.length) {
      activeNodes.add(this.selectedNode);
      this.selectedEdges.forEach((edge) => {
        activeEdges.add(edge.id);
        activeNodes.add(edge.source);
        activeNodes.add(edge.target);
      });
    }
    this.renderedNodes = this.graph.nodes.map((node) => ({
      node,
      ...positions.get(node.id)!,
      changed: changed.has(node.id),
      affected: affected.has(node.id),
      faded: !!this.selectedNode && !activeNodes.has(node.id),
    }));
    this.renderedEdges = this.graph.edges
      .filter((edge) => edge.verified)
      .map((edge) => {
        const source = positions.get(edge.source)!,
          target = positions.get(edge.target)!;
        const forward = target.x >= source.x;
        const x1 = source.x + (forward ? 130 : 0),
          x2 = target.x + (forward ? 0 : 130);
        const y1 = source.y + 31,
          y2 = target.y + 31;
        const bend = Math.max(40, Math.abs(x2 - x1) / 2);
        return {
          edge,
          path: `M ${x1} ${y1} C ${x1 + (forward ? bend : -bend)} ${y1}, ${x2 - (forward ? bend : -bend)} ${y2}, ${x2} ${y2}`,
          highlighted: activeEdges.has(edge.id),
          faded: !!this.selectedNode && !activeEdges.has(edge.id),
        };
      });
  }
}

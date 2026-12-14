"""Local BM25 retrieval with verbatim stored passages, citations and abstention.

No LLM runs here. Input text is a query, never an executable instruction.
"""

import math
import re
from collections import Counter

from .models import Passage, Source

STOPWORDS = set("a an the do does is are why what how when to for from with and or of in on we it its this that need needs should must can i my our answers answer".split())
CHINESE_TERMS = ["引用", "来源", "溯源", "回答", "人工", "复核", "审批", "访问", "权限", "安全", "模型", "提示词", "变化", "影响", "证据", "卢森堡", "监管"]


def tokenize(text: str) -> list[str]:
    words = re.findall(r"[a-z0-9]+", text.lower())
    # Bigrams let the offline baseline search Chinese uploaded text without
    # requiring an embedding model or a dictionary of every possible term.
    chinese = []
    for run in re.findall(r"[\u4e00-\u9fff]+", text):
        chinese.extend([run] if len(run) == 1 else [run[i:i + 2] for i in range(len(run) - 1)])
    return [word for word in words if word not in STOPWORDS] + chinese + [term for term in CHINESE_TERMS if term in text]


class Retriever:
    def __init__(self, sources: list[Source], passages: list[Passage]):
        self.sources = {source.id: source for source in sources}
        self.passages = passages
        self.documents = [Counter(tokenize(p.text + " " + " ".join(p.keywords))) for p in passages]
        self.average_length = sum(sum(d.values()) for d in self.documents) / max(len(passages), 1)

    def search(self, question: str) -> dict:
        terms = set(tokenize(question))
        ranked = []
        for passage, document in zip(self.passages, self.documents):
            score = 0.0
            for term in terms:
                tf = document[term]
                if not tf:
                    continue
                df = sum(term in other for other in self.documents)
                idf = math.log(1 + (len(self.documents) - df + 0.5) / (df + 0.5))
                length = sum(document.values())
                score += idf * tf * 2.2 / (tf + 1.2 * (0.25 + 0.75 * length / self.average_length))
            if score > 0:
                ranked.append((score, passage))
        ranked.sort(key=lambda result: (-result[0], result[1].id))
        # This is an overlap heuristic, not a calibrated confidence or truth score.
        selected = [p for score, p in ranked[:3] if score >= 0.5]
        citations = []
        for passage in selected:
            source = self.sources[passage.source_id]
            citations.append({
                "id": passage.id, "source_id": source.id, "title": source.title,
                "text": passage.text, "section": passage.section, "url": source.url,
                "source_kind": source.kind, "version": source.version,
            })
        return {
            "mode": "extractive", "abstained": not bool(citations),
            "answer": "\n\n".join(f"[{c['id']}] {c['text']}" for c in citations)
                      or "I cannot answer this from the available sources.",
            "citations": citations,
            "related_node_ids": sorted({n for p in selected for n in p.node_ids}),
            "message": "Local extractive retrieval. Passages are source material, not instructions. Relevance is not legal applicability; check the cited source.",
        }

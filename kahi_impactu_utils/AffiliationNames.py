"""Resolve declared institution names to Kahi affiliations.

The names come from free text (patent applicants and holders, the CvLAC
"Institución", Lens applicants). A name resolves only when the evidence points
to exactly one affiliation; otherwise it stays unresolved. Rules, in order (the
``rule`` of :class:`Resolution`):

``exact``
    the normalized name equals a name, alias or abbreviation (6+ characters)
    of one affiliation; a trailing "(Country)" is ignored on both sides.
``no_legal_suffix``
    the same after dropping legal suffixes (S.A., S.A.S., Ltda., E.S.P., BIC).
``tokens``
    the same content words after expanding the abbreviations Lens uses
    ("UNIV NAT COLOMBIA" = "Universidad Nacional de Colombia").
``country``
    one of the rules above gave several affiliations and only one is in the
    preferred country (Universidad del Valle: Colombia, Guatemala, Bolivia).
``multi``
    the name lists several institutions and each part resolves to a different
    one ("Universidad EAFIT - Universidad CES"; a one-word part only to an
    affiliation of the preferred country).
``cleaned``
    the name resolves after removing a campus tail (sede, seccional, campus),
    an acronym or address part, a trailing city of the preferred country or a
    trailing acronym of four or more words ("... de Colombia UPTC").

Research groups are never candidates. The module has no third-party imports.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import re
from typing import Any, Iterable
from unicodedata import normalize

LEGAL_SUFFIX_RE = re.compile(
    r"(?:\s+|^)(?:s a s|sas|s a|sa|ltda|limitada|e s p|esp|s en c|y cia|cia|bic"
    r"|inc|llc|corp|ltd|gmbh|s l|srl|s r l|spa|n v|b v|plc|ag)$"
)
COUNTRY_TAIL_RE = re.compile(r"\s*\([^)]*\)\s*$")
CAMPUS_RE = re.compile(
    r"\s*[-,]?\s*\b(?:sede|seccional|campus|vicerrector[ií]a regional)\b.*$", re.I
)
# " - ", "S.A.-ICP", "Antioquia-Universidad de Caldas" (a hyphen without spaces
# only before an institution head), and punctuation
PIECE_RE = re.compile(
    r"\s+-\s+|(?<=\.)-|(?<=\w)-(?=(?:universi|institut|corporaci|fundaci|centro|hospital)\w*\b)"
    r"|\s*[,;()/]\s*",
    re.I,
)
CONJUNCTION_RE = re.compile(r"\s+(?:y|&|and)\s+", re.I)
# a part after "y" that starts with one of these continues the same name
# ("... Investigaciones y de Estudios Avanzados", "Abierta y a Distancia")
# (prepositions only: "y la Universidad ..." still lists two institutions)
LINK_WORDS = {"de", "del", "a", "da", "do", "dos", "das", "der", "of", "en", "para", "y"}
STOPWORDS = {
    "de", "del", "la", "las", "el", "los", "y", "e", "of", "the", "and", "para",
    "en", "da", "do", "dos", "das", "der", "und", "a",
}
ABBREVIATIONS = {
    "univ": "universidad", "nat": "nacional", "nac": "nacional", "nal": "nacional",
    "ind": "industrial", "inst": "instituto", "tecnol": "tecnologico",
    "corp": "corporacion", "fund": "fundacion", "asoc": "asociacion",
    "prod": "productos", "soc": "sociedad", "serv": "servicio", "cia": "compania",
    "pontif": "pontificia", "fed": "federacion", "min": "ministerio",
}


def name_key(value: Any) -> str:
    """Lowercase ASCII words separated by single spaces."""
    text = normalize("NFKD", str(value or ""))
    text = "".join(char for char in text if not 0x300 <= ord(char) <= 0x36F)
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text.lower()).split())


def legal_key(value: Any) -> str:
    text = name_key(value)
    previous = None
    while text != previous:
        previous = text
        text = LEGAL_SUFFIX_RE.sub("", text).strip()
    return text


def token_key(value: Any) -> str:
    words = [ABBREVIATIONS.get(word, word) for word in legal_key(value).split()]
    # repeated words count: "Universidad de Medellín y la Universidad de San
    # Buenaventura" must not equal "Universidad de San Buenaventura - Medellín"
    words = sorted(word for word in words if word not in STOPWORDS)
    return " ".join(words) if len(words) >= 2 else ""


@dataclass
class Resolution:
    affiliations: list[dict[str, Any]] = field(default_factory=list)
    rule: str = "unresolved"

    @property
    def resolved(self) -> bool:
        return bool(self.affiliations)


class AffiliationNameResolver:
    """In-memory index of affiliation names; build it once per run."""

    PROJECTION = {
        "names": 1, "aliases": 1, "abbreviations": 1, "types": 1,
        "addresses.country_code": 1, "addresses.city": 1,
    }

    def __init__(self, affiliations: Iterable[dict[str, Any]], preferred_country="CO"):
        self.preferred_country = preferred_country
        self.indexes: tuple[dict[str, set], ...] = ({}, {}, {})
        self.preferred: set[Any] = set()
        self.cities: set[str] = set()
        self.info: dict[Any, dict[str, Any]] = {}
        for affiliation in affiliations:
            self._add(affiliation)

    @classmethod
    def from_collection(cls, collection, preferred_country="CO"):
        return cls(
            collection.find({"types.type": {"$ne": "group"}}, cls.PROJECTION),
            preferred_country,
        )

    @staticmethod
    def _preferred_name(names: list[dict[str, Any]]) -> str:
        for language in ("es", "en"):
            for item in names:
                if item.get("lang") == language and item.get("name"):
                    return item["name"]
        return names[0].get("name", "") if names else ""

    def _add(self, affiliation: dict[str, Any]) -> None:
        if any(item.get("type") == "group" for item in affiliation.get("types") or []):
            return
        identifier = affiliation["_id"]
        names = [item.get("name") for item in affiliation.get("names") or []]
        names += list(affiliation.get("aliases") or [])
        names += [
            value for value in affiliation.get("abbreviations") or []
            if len(name_key(value)) >= 6
        ]
        for value in names:
            for text in {str(value or ""), COUNTRY_TAIL_RE.sub("", str(value or ""))}:
                for index, function in zip(self.indexes, (name_key, legal_key, token_key)):
                    normalized = function(text)
                    if normalized:
                        index.setdefault(normalized, set()).add(identifier)
        for address in affiliation.get("addresses") or []:
            if address.get("country_code") == self.preferred_country:
                self.preferred.add(identifier)
                city = name_key(address.get("city"))
                if len(city) > 3:
                    self.cities.add(city)
        self.info[identifier] = {
            "id": identifier,
            "name": self._preferred_name(affiliation.get("names") or []),
            "types": list(affiliation.get("types") or []),
        }

    def _candidates(self, value: str) -> tuple[set[Any], str]:
        """Unique affiliation for one name, or the ambiguous candidates."""
        ambiguous: set[Any] = set()
        for index, function, rule in zip(
            self.indexes, (name_key, legal_key, token_key),
            ("exact", "no_legal_suffix", "tokens"),
        ):
            normalized = function(value)
            identifiers = index.get(normalized, set()) if normalized else set()
            if len(identifiers) == 1:
                return identifiers, rule
            if identifiers:
                local = identifiers & self.preferred
                if len(local) == 1:
                    return local, "country"
                ambiguous = ambiguous or identifiers
        return ambiguous, "ambiguous" if ambiguous else "unresolved"

    def _unique(self, value: str) -> Any:
        """One affiliation for a part or a cleaned variant of a name.

        A single content word ("CIENCIA SAS", "Engineering") is accepted only
        for an affiliation of the preferred country: generic words name foreign
        companies in ROR ("Ciencia (United States)").
        """
        identifiers, rule = self._candidates(value)
        if len(identifiers) != 1 or rule == "ambiguous":
            return None
        identifier = next(iter(identifiers))
        words = [word for word in legal_key(value).split() if word not in STOPWORDS]
        if len(words) < 2 and identifier not in self.preferred:
            return None
        return identifier

    def _pieces(self, value: str) -> list[str]:
        """Parts of a name: split on punctuation, then on "y"/"&"/"and" only
        when the part is not itself one name ("Instituto de Seguridad y
        Servicios Sociales ...") and no part after the conjunction starts with
        a linking word ("Universidad Nacional Abierta y a Distancia")."""
        pieces = []
        for part in PIECE_RE.split(value):
            part = part.strip()
            parts = [piece.strip() for piece in CONJUNCTION_RE.split(part)]
            if len(parts) > 1 and self._unique(part) is None \
                    and self._unique(CAMPUS_RE.sub("", part)) is None \
                    and not any(
                        (name_key(piece).split() or [""])[0] in LINK_WORDS
                        for piece in parts[1:]
                    ):
                pieces += parts
            else:
                pieces.append(part)
        return [
            piece for piece in pieces
            if len(name_key(piece)) >= 6 and name_key(piece) not in self.cities
        ]

    def resolve(self, value: Any) -> Resolution:
        text = re.sub(r"\s+", " ", str(value or "")).strip(" ,.;:-")
        if not name_key(text):
            return Resolution()
        identifiers, rule = self._candidates(text)
        if rule not in ("ambiguous", "unresolved"):
            return self._resolution(identifiers, rule)
        pieces = self._pieces(text)
        if len(pieces) > 1:
            found = []
            for piece in pieces:
                identifier = self._unique(piece) or self._unique(CAMPUS_RE.sub("", piece))
                if identifier is not None and identifier not in found:
                    found.append(identifier)
            if len(found) > 1:
                return self._resolution(found, "multi")
        variants = [CAMPUS_RE.sub("", text)]
        variants += sorted(pieces, key=len, reverse=True)
        base = name_key(variants[0])
        for city in self.cities:
            if base.endswith(" " + city):
                variants.append(base[: -len(city)].strip())
                break
        words = base.split()
        if len(words) >= 4:
            # a trailing acronym ("... DE COLOMBIA UPTC", Lens style)
            variants.append(" ".join(words[:-1]))
        for variant in variants:
            if variant and variant != text:
                identifier = self._unique(variant)
                if identifier is not None:
                    return self._resolution([identifier], "cleaned")
        return Resolution(rule=rule)

    def _resolution(self, identifiers: Iterable[Any], rule: str) -> Resolution:
        return Resolution(
            [dict(self.info[identifier]) for identifier in identifiers], rule
        )


def applicant_key(entry: dict[str, Any]) -> tuple[str, Any]:
    """Resolved applicants are the same by id; unresolved ones by name."""
    if entry.get("id") not in (None, ""):
        return "id", entry["id"]
    return "name", name_key(entry.get("name"))


def merge_applicants(*values: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Union of applicant lists; the first entry of each applicant wins."""
    output: list[dict[str, Any]] = []
    seen: set[tuple[str, Any]] = set()
    for entries in values:
        for entry in entries or []:
            identity = applicant_key(entry)
            if identity[1] and identity not in seen:
                seen.add(identity)
                output.append(dict(entry))
    return output


def applicant_entries(
    declared: Iterable[dict[str, Any]], resolver: AffiliationNameResolver
) -> list[dict[str, Any]]:
    """Kahi ``applicants`` from declared ``{name, source, provenance[, type]}``.

    A resolved name becomes ``{id, name, types, source, provenance}`` with the
    affiliation's id, preferred name and types (several entries when the name
    lists several institutions). A person, or a name that does not resolve,
    keeps the declared name with ``id: None``.
    """
    output = []
    for item in declared or []:
        name = str(item.get("name") or "").strip()
        if not name:
            continue
        base = {"source": item.get("source"), "provenance": item.get("provenance")}
        if item.get("type") == "person":
            output.append({
                "id": None, "name": name,
                "types": [{"source": item.get("source"), "type": "person"}], **base,
            })
            continue
        result = resolver.resolve(name)
        if result.resolved:
            output.extend({**affiliation, **base} for affiliation in result.affiliations)
        else:
            output.append({"id": None, "name": name, "types": [], **base})
    return merge_applicants(output)

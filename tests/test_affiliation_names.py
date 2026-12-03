from kahi_impactu_utils.AffiliationNames import (
    AffiliationNameResolver,
    legal_key,
    token_key,
)


def affiliation(identifier, name, country="CO", city="Bogotá", types=("education",),
                abbreviations=(), lang="es"):
    return {
        "_id": identifier,
        "names": [{"name": name, "lang": lang, "source": "ror"}],
        "abbreviations": list(abbreviations),
        "types": [{"source": "ror", "type": value} for value in types],
        "addresses": [{"country_code": country, "city": city}],
    }


RESOLVER = AffiliationNameResolver([
    affiliation("059yx9a68", "Universidad Nacional de Colombia"),
    affiliation("00jb9vg53", "Universidad del Valle", city="Cali"),
    affiliation("02xw8cw23", "Universidad del Valle", country="GT", city="Guatemala"),
    affiliation("034me3y30", "Universidad del Valle", country="BO", city="Cochabamba"),
    affiliation("03y3y9v44", "Universidad EAFIT", city="Medellín"),
    affiliation("037p13h95", "Universidad CES", city="Medellín"),
    affiliation("05gsrh908", "Ecopetrol (Colombia)", types=("company",)),
    affiliation("532400000881", "ALPINA PRODUCTOS ALIMENTICIOS SA", types=("company",)),
    affiliation("00xc1d948", "Universidad Industrial de Santander", city="Bucaramanga"),
    affiliation("05n0gsn30", "Universidad Militar Nueva Granada"),
    affiliation("01x628269", "Universidad Santo Tomás"),
    affiliation("02vbtzd72", "Universidad Santo Tomás", country="CL", city="Santiago"),
    affiliation("COL0010815", "CINTROP", types=("group",)),
])


def resolve(name):
    result = RESOLVER.resolve(name)
    return result.rule, [item["id"] for item in result.affiliations]


def test_keys():
    assert legal_key("Alpina Productos Alimenticios S.A. BIC") == "alpina productos alimenticios"
    assert token_key("UNIV NAT COLOMBIA") == token_key("Universidad Nacional de Colombia")
    assert token_key("Ecopetrol") == ""


def test_exact_legal_and_lens_abbreviations():
    assert resolve("UNIVERSIDAD NACIONAL DE COLOMBIA") == ("exact", ["059yx9a68"])
    assert resolve("Ecopetrol") == ("exact", ["05gsrh908"])
    assert resolve("ALPINA PRODUCTOS ALIMENTICIOS S.A. BIC") == ("no_legal_suffix", ["532400000881"])
    assert resolve("UNIV IND DE SANTANDER") == ("tokens", ["00xc1d948"])


def test_preferred_country_breaks_ties():
    assert resolve("Universidad del Valle") == ("country", ["00jb9vg53"])
    assert resolve("Universidad Santo Tomás Bucaramanga") == ("cleaned", ["01x628269"])


def test_several_institutions_in_one_name():
    assert resolve("Universidad EAFIT - Universidad CES") == ("multi", ["03y3y9v44", "037p13h95"])


def test_campus_acronym_address_and_legal_tails_are_cleaned():
    assert resolve("UNIVERSIDAD NACIONAL DE COLOMBIA SEDE MEDELLÍN") == ("cleaned", ["059yx9a68"])
    assert resolve("Universidad Militar Nueva Granada, UMNG") == ("cleaned", ["05n0gsn30"])
    assert resolve("ECOPETROL S.A.-ICP") == ("cleaned", ["05gsrh908"])
    assert resolve("Universidad Industrial de Santander, Carrera 27 Calle 9, Bucaramanga") == (
        "cleaned", ["00xc1d948"]
    )


def test_groups_unknown_and_ambiguous_names_do_not_resolve():
    assert resolve("CINTROP") == ("unresolved", [])
    assert resolve("Bouygues Telecom") == ("unresolved", [])
    ambiguous = AffiliationNameResolver([
        affiliation("a", "Instituto Uno", country="PE"),
        affiliation("b", "Instituto Uno", country="MX"),
    ])
    assert ambiguous.resolve("Instituto Uno").rule == "ambiguous"
    assert not ambiguous.resolve("Instituto Uno").resolved


def test_resolution_carries_name_and_types():
    result = RESOLVER.resolve("UNIV NAT COLOMBIA")
    assert result.affiliations == [{
        "id": "059yx9a68", "name": "Universidad Nacional de Colombia",
        "types": [{"source": "ror", "type": "education"}],
    }]


def test_applicant_entries_resolve_split_and_keep_unresolved_names():
    from kahi_impactu_utils.AffiliationNames import applicant_entries, merge_applicants
    declared = [
        {"name": "Universidad EAFIT - Universidad CES", "source": "minciencias", "provenance": "cvlac"},
        {"name": "UNIVERSIDAD EAFIT", "source": "minciencias", "provenance": "gruplac"},
        {"name": "Bouygues Telecom", "source": "minciencias", "provenance": "cvlac"},
        {"name": "Sara M Robledo", "source": "minciencias", "provenance": "gruplac", "type": "person"},
    ]
    entries = applicant_entries(declared, RESOLVER)
    assert [(item["id"], item["name"], item["provenance"]) for item in entries] == [
        ("03y3y9v44", "Universidad EAFIT", "cvlac"),
        ("037p13h95", "Universidad CES", "cvlac"),
        (None, "Bouygues Telecom", "cvlac"),
        (None, "Sara M Robledo", "gruplac"),
    ]
    assert entries[3]["types"] == [{"source": "minciencias", "type": "person"}]
    lens = [{"id": "03y3y9v44", "name": "Universidad EAFIT", "types": [], "source": "lens",
             "provenance": "lens"}]
    assert merge_applicants(entries, lens) == entries


def test_trailing_acronym_is_dropped_only_from_long_names():
    resolver = AffiliationNameResolver([
        affiliation("04vdmbk59", "Universidad Pedagógica y Tecnológica de Colombia", city="Tunja"),
    ])
    assert resolver.resolve("UNIV PEDAGOGICA Y TECNOLOGICA DE COLOMBIA UPTC").rule == "cleaned"
    assert resolver.resolve("Universidad Pedagógica UPTC").rule == "unresolved"


def test_one_word_parts_resolve_only_to_preferred_country():
    resolver = AffiliationNameResolver([
        affiliation("038s2v152", "Ciencia (United States)", country="US", types=("company",)),
        affiliation("05gsrh908", "Ecopetrol (Colombia)", types=("company",)),
        affiliation("03bp5hc83", "Universidad de Antioquia", city="Medellín"),
        affiliation("04fybn584", "Universidad del Cauca", city="Popayán"),
    ])
    assert resolver.resolve("BELLEZA Y CIENCIA SAS").rule == "unresolved"
    assert resolver.resolve("ECOPETROL S.A.-ICP").rule == "cleaned"
    result = resolver.resolve("Universidad de Antioquia / Universidad del Cauca")
    assert (result.rule, [item["id"] for item in result.affiliations]) == (
        "multi", ["03bp5hc83", "04fybn584"]
    )


def test_conjunction_inside_a_name_is_not_a_separator():
    resolver = AffiliationNameResolver([
        affiliation("047179s14", "Universidad Nacional Abierta y a Distancia"),
        affiliation("02gz76y84", "Universidad Nacional Abierta", country="VE", city="Caracas"),
        affiliation("01r0dam38", "Corporación Universitaria Minuto de Dios"),
        affiliation("05gsrh908", "Ecopetrol (Colombia)", types=("company",)),
        affiliation("00xc1d948", "Universidad Industrial de Santander", city="Bucaramanga"),
    ])
    result = resolver.resolve(
        "UNIVERSIDAD NACIONAL ABIERTA Y A DISTANCIA - UNAD - "
        "CORPORACIÓN UNIVERSITARIA MINUTO DE DIOS - UNIMINUTO"
    )
    assert (result.rule, [item["id"] for item in result.affiliations]) == (
        "multi", ["047179s14", "01r0dam38"]
    )
    result = resolver.resolve("Ecopetrol S.A. y Universidad Industrial de Santander")
    assert [item["id"] for item in result.affiliations] == ["05gsrh908", "00xc1d948"]


def test_conjunction_followed_by_a_linking_word_continues_the_name():
    resolver = AffiliationNameResolver([
        affiliation("000y6ah26", "Centro de Investigaciones", country="EC", city="Quito"),
        affiliation("00xc1d948", "Universidad Industrial de Santander", city="Bucaramanga"),
    ])
    result = resolver.resolve(
        "UNIVERSIDAD INDUSTRIAL DE SANTANDER, CENTRO DE INVESTIGACIONES Y DE ESTUDIOS "
        "AVANZADOS DEL INSTITUTO POLITECNICO"
    )
    assert [item["id"] for item in result.affiliations] == ["00xc1d948"]
    resolver = AffiliationNameResolver([
        affiliation("030kw0b65", "Universidad de Medellín", city="Medellín"),
        affiliation("00t8evd13", "Universidad de San Buenaventura"),
        affiliation("IUA_78f7f053ee8f", "Universidad De San Buenaventura - Medellin",
                    city="Medellín"),
    ])
    result = resolver.resolve(
        "UNIVERSIDAD DE MEDELLÍN y la UNIVERSIDAD DE SAN BUENAVENTURA SECCIONAL MEDELLÍN"
    )
    assert [item["id"] for item in result.affiliations] == ["030kw0b65", "00t8evd13"]


def test_hyphen_before_an_institution_head_separates_names():
    resolver = AffiliationNameResolver([
        affiliation("03bp5hc83", "Universidad de Antioquia", city="Medellín"),
        affiliation("00cgxvb39", "Universidad de Caldas", city="Manizales"),
    ])
    result = resolver.resolve("Universidad de Antioquia-Universidad de Caldas")
    assert (result.rule, [item["id"] for item in result.affiliations]) == (
        "multi", ["03bp5hc83", "00cgxvb39"]
    )

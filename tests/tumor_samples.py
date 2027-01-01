"""A made-up portal of tumor studies that answers like cBioPortal."""

import json

import httpx

STUDY = "blca_made_2020"
TP53, FGFR3, ERBB2 = 7157, 2261, 2064
GENES = {TP53: "TP53", FGFR3: "FGFR3", ERBB2: "ERBB2"}
ALIASES = {"HER2": [ERBB2], "P53": [TP53], "TWICE": [TP53, FGFR3]}
SMALL_PANEL = {TP53}


def profile(name, kind, form, **more):
    about = {"name": name, "description": f"{name} of made-up tumors"}
    return {
        "molecularProfileId": f"{STUDY}_{name}",
        "molecularAlterationType": kind,
        "datatype": form,
        **about,
        **more,
    }


class Portal:
    """Six samples of five patients. S5 was tested for one gene only, and S6 for none."""

    def __init__(self):
        self.requests, self.away, self.broken = [], False, 0
        self.study = {
            "studyId": STUDY,
            "publicStudy": True,
            "name": "Bladder Cancer (Made up, 2020)",
            "description": "Bladder tumors of made-up people.",
            "citation": "Doe et al. Made-up Journal 2020",
            "pmid": "12345678",
            "cancerType": {"name": "Bladder Cancer"},
            "allSampleCount": 6,
            "sequencedSampleCount": 5,
            "cnaSampleCount": 4,
            "mrnaRnaSeqV2SampleCount": 4,
        }
        self.studies = [
            self.study,
            {
                **self.study,
                "studyId": "brca_made",
                "name": "Breast Cancer (Made up)",
                "description": "",
            }
            | {"cancerType": {"name": "Breast Cancer"}, "allSampleCount": 900},
            {**self.study, "studyId": "secret_made", "publicStudy": False},
        ]
        # What other studies record.
        self.recorded = {"brca_made": [("SMOKER", "Smoking History")]}
        self.samples = {"S1-01": "P1", "S2-01": "P2", "S3-01": "P3"}
        self.samples |= {"S4-01": "P4", "S5-01": "P5", "S5-06": "P5"}
        self.attributes = [
            ("OS_MONTHS", "Overall Survival (Months)", True),
            ("OS_STATUS", "Overall Survival Status", True),
            ("SEX", "Sex", True),
            ("SAMPLE_TYPE", "Sample Type", False),
            ("GRADE", "Sex", False),
        ]
        self.clinical = {
            "P1": {"OS_MONTHS": "10.5", "OS_STATUS": "1:DECEASED", "SEX": "Male"},
            "P2": {"OS_MONTHS": "30", "OS_STATUS": "0:LIVING", "SEX": "Female"},
            "P3": {"OS_MONTHS": "22.25", "OS_STATUS": "1:DECEASED"},
            "P4": {"OS_MONTHS": "7", "OS_STATUS": "0:LIVING", "SEX": "Male"},
            "P5": {"OS_MONTHS": "41", "OS_STATUS": "0:LIVING", "SEX": "Female"},
            **{s: {"SAMPLE_TYPE": "Primary", "GRADE": "High"} for s in self.samples},
        }
        self.clinical["S5-06"] = {"SAMPLE_TYPE": "Metastasis"}
        self.profiles = [
            profile("mutations", "MUTATION_EXTENDED", "MAF"),
            profile("cna", "COPY_NUMBER_ALTERATION", "DISCRETE"),
            profile("log2_cna", "COPY_NUMBER_ALTERATION", "LOG2-VALUE"),
            profile("mrna", "MRNA_EXPRESSION", "CONTINUOUS"),
            profile("mrna_z", "MRNA_EXPRESSION", "Z-SCORE"),
        ]
        # The genes that were looked at in each sample. None stands for all.
        self.tested = {
            "mutations": {
                **{s: None for s in ("S1-01", "S2-01", "S3-01", "S4-01")},
                "S5-01": "SMALL",
            },
            "cna": {s: None for s in ("S1-01", "S2-01", "S3-01", "S4-01")},
        }
        self.tested["mrna"] = self.tested["mrna_z"] = self.tested["cna"]
        self.mutations = [
            ("S1-01", TP53, "R175H", "Missense_Mutation"),
            ("S1-01", TP53, "R175H", "Missense_Mutation"),
            ("S1-01", TP53, "Q100*", "Nonsense_Mutation"),
            ("S5-01", TP53, "NA", "Splice_Site"),
            ("S3-01", FGFR3, "S249C", "Missense_Mutation"),
        ]
        self.levels = {
            "cna": {(s, g): 0 for s in self.tested["cna"] for g in GENES} | {("S2-01", ERBB2): 2},
            "mrna": {
                (s, g): float(f"{n}.{g}")
                for n, s in enumerate(self.tested["cna"], 1)
                for g in GENES
            },
        }
        self.levels["mrna_z"] = {k: v - 2.5 for k, v in self.levels["mrna"].items()}
        del self.levels["mrna"][("S4-01", ERBB2)]

    def __call__(self, request):
        self.requests.append(request)
        if self.away:
            return httpx.Response(503)
        if self.broken:
            self.broken -= 1
            return httpx.Response(502)
        body = json.loads(request.content) if request.content else None
        found = self.answer(request.url.path.removeprefix("/api/"), request.url.params, body)
        return httpx.Response(404 if found is None else 200, json=found)

    def answer(self, path, params, body):
        parts = path.split("/")
        if path == "studies":
            return self.studies
        if path == "clinical-attributes":
            return [
                {"studyId": s, "clinicalAttributeId": k, "displayName": name}
                for s, own in {STUDY: self.attributes, **self.recorded}.items()
                for k, name, *_ in own
            ]
        if path == "mutated-genes/fetch":
            return [
                self.often("TP53", 2, 5),
                self.often("FGFR3", 1, 4),
                # One gene in one sample says nothing about the others.
                self.often("RARE", 1, 1),
            ]
        if path == "genes/fetch":
            return [self.gene(k) for k, v in GENES.items() if v in body]
        if path == "genes":
            return [self.gene(k) for k in ALIASES.get(params["alias"], [])]
        if parts[0] == "gene-panels":
            return {"genePanelId": parts[1], "genes": [{"entrezGeneId": g} for g in SMALL_PANEL]}
        if parts[0] == "molecular-profiles":
            return self.measured(parts[1].removeprefix(STUDY + "_"), parts[2], body)
        if parts[1] != STUDY:
            return None
        if len(parts) == 2:
            return self.study
        if parts[2] == "clinical-attributes":
            return [
                {"clinicalAttributeId": k, "displayName": name, "patientAttribute": of_patient}
                for k, name, of_patient in self.attributes
            ]
        if parts[2] == "molecular-profiles":
            return self.profiles
        if parts[2] == "samples":
            return [{"sampleId": s, "patientId": p} for s, p in self.samples.items()]
        if parts[2] == "clinical-data":
            field = "patientId" if params["clinicalDataType"] == "PATIENT" else "sampleId"
            return [
                {field: i, "clinicalAttributeId": k, "value": self.clinical[i][k]}
                for i in body["ids"]
                for k in body["attributeIds"]
                if k in self.clinical[i]
            ]

    def often(self, gene, altered, tested):
        return {
            "hugoGeneSymbol": gene,
            "numberOfAlteredCases": altered,
            "numberOfProfiledCases": tested,
        }

    def gene(self, number):
        return {"entrezGeneId": number, "hugoGeneSymbol": GENES[number]}

    def measured(self, what, form, body):
        if form == "gene-panel-data":
            return [
                {
                    "sampleId": s,
                    "profiled": s in self.tested[what],
                    **({"genePanelId": p} if (p := self.tested[what].get(s)) else {}),
                }
                for s in self.samples
            ]
        if form == "mutations":
            return [
                {"sampleId": s, "entrezGeneId": g, "proteinChange": how, "mutationType": kind}
                for s, g, how, kind in self.mutations
                if g in body["entrezGeneIds"]
            ]
        return [
            {"sampleId": s, "entrezGeneId": g, "value": v}
            for (s, g), v in self.levels[what].items()
            if g in body["entrezGeneIds"]
        ]

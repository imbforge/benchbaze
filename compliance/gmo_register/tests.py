import io
from datetime import date
from unittest import skip
from unittest.mock import Mock, PropertyMock, patch

from bs4 import BeautifulSoup
from django.contrib.auth import get_user_model
from django.contrib.admin.utils import lookup_field
from django.contrib.contenttypes.models import ContentType
from django.forms import ValidationError
from django.template.loader import render_to_string
from django.test import SimpleTestCase
from django.utils.html import conditional_escape
from django_tenants.test.cases import FastTenantTestCase
from openpyxl import Workbook

from collection.oligo.models import Oligo
from collection.otherbacteriumstrain.models import OtherBacteriumStrain
from collection.shared.search import FieldSpecies
from collection.shared.utilities import get_gmo_register_sequence_features
from collection.wormstrain.models import WormStrain
from common.actions import create_export_resource
from common.admin_site import admin_site
from compliance.utilities import (
    annotate_queryset_with_parent_species,
)

from .admin import GmoRegisterEntryAdmin
from .filters import (
    OrganismDestroyedDateFilter,
    OrganismEffectiveCreatedDateFilter,
)
from .models import (
    GenTechMethod,
    GmoRegisterEntry,
    Header,
    NucleicAcidPurity,
    NucleicAcidRisk,
    Project,
    SequenceFeature,
    SequenceFeatureAlias,
    Species,
    ZkbsCellLine,
    ZkbsOncogene,
    ZkbsPlasmid,
)
from .search import (
    GmoRegisterEntryEffectiveCreatedDateField,
)
from .update_zkbs_records import (
    update_zkbs_celllines,
    update_zkbs_oncogenes,
    update_zkbs_plasmids,
)
from .utils import build_formz_context

User = get_user_model()


class FormzProjectGroupingTests(SimpleTestCase):
    def build_context(self, projects):
        class Entry:
            objects = GmoRegisterEntry.objects

            def __init__(self):
                self.content_object = Mock(
                    gmo_register_sequence_features=[],
                    gmo_register_locations=[],
                    all_instock_viruses=[],
                    integrated_dna_oligos=None,
                )
                self.content_object.all_instock_plasmids.prefetch_related.return_value = []
                self.projects = Mock()
                self.projects.select_related.return_value = projects
                self.ecoli_strains = Mock()
                self.ecoli_strains.all.return_value = []
                self.gentech_methods = Mock()
                self.gentech_methods.all.return_value = []

            def get_effective_zkbs_cell_line(self):
                return None

        return build_formz_context(Entry(), None)

    def test_children_share_one_group(self):
        parent1 = Project(id=1, short_title="Parent")
        parent2 = Project(id=1, short_title="Parent")
        child1 = Project(id=2, parent_project=parent1)
        child2 = Project(id=3, parent_project=parent2)
        projects = [child1, child2]

        context = self.build_context(projects)

        self.assertEqual(len(context["projects"]), 1)
        self.assertEqual(context["projects"][0], parent1)
        self.assertEqual(context["projects"][0].child_projects, projects)
        self.assertNotIn("parent_projects", context)

    def test_explicit_parent_is_not_duplicated_regardless_of_order(self):
        for parent_first in (True, False):
            with self.subTest(parent_first=parent_first):
                parent = Project(id=1)
                child = Project(id=2, parent_project=Project(id=1))
                projects = [parent, child] if parent_first else [child, parent]

                context = self.build_context(projects)

                self.assertEqual(len(context["projects"]), 1)
                self.assertEqual(context["projects"][0], parent)
                self.assertEqual(context["projects"][0].child_projects, [child])

    def test_empty_and_unrelated_projects(self):
        self.assertEqual(self.build_context([])["projects"], [])
        projects = [Project(id=1), Project(id=2)]
        context = self.build_context(projects)
        self.assertEqual(context["projects"], projects)
        self.assertEqual([project.child_projects for project in projects], [[], []])

    def test_export_renders_parent_and_all_children_with_classifications(self):
        parent = Project(id=1, title="Parent", genetic_work_classification="Parent S2")
        child1 = Project(
            id=2,
            title="Child One",
            parent_project=parent,
            genetic_work_classification="Child S2",
        )
        child2 = Project(id=3, title="Child Two", parent_project=Project(id=1))
        context = self.build_context([child1, child2])

        html = render_to_string(
            "admin/compliance/gmoregisterentry/formz_for_export.html",
            {"projects": context["projects"]},
        )

        for value in ("Parent", "Parent S2", "Child One", "Child S2", "Child Two"):
            self.assertIn(value, html)
        self.assertIn(
            "(Child One - Einstufung der gentechnischen S2-Arbeiten: Child S2, Child Two)",
            BeautifulSoup(html, "html.parser").get_text(),
        )

    def test_admin_renders_grouped_project_links(self):
        parent = Project(id=1, short_title="Parent")
        child1 = Project(id=2, short_title="Child One", parent_project=parent)
        child2 = Project(id=3, short_title="Child Two", parent_project=Project(id=1))
        projects = self.build_context([child1, child2])["projects"]

        html = render_to_string(
            "admin/compliance/gmoregisterentry/formz.html",
            {
                "projects": projects,
                "app_label": "compliance",
                "opts": GmoRegisterEntry._meta,
            },
        )

        links = BeautifulSoup(html, "html.parser").select(
            "a.magnific-popup-iframe-gmo-register-project"
        )
        self.assertEqual(
            [link.get_text(strip=True) for link in links],
            ["Parent", "Child One", "Child Two"],
        )
        self.assertIn(
            "(Child One, Child Two)", BeautifulSoup(html, "html.parser").get_text()
        )


class GmoRegisterEntryProjectDisplayTests(SimpleTestCase):
    def test_project_titles_are_grouped_and_escaped_for_html(self):
        parent = Project(id=1, short_title_english="Parent <A>")
        child1 = Project(id=2, short_title_english="Child 1", parent_project=parent)
        child2 = Project(
            id=3, short_title_english="Child & 2", parent_project=Project(id=1)
        )
        standalone = Project(id=4, short_title_english="Standalone")
        entry = Mock()
        entry.projects.all.return_value = [child1, child2, standalone]

        result = GmoRegisterEntry.projects_formatted(entry)

        expected = (
            "<strong>Parent &lt;A&gt;</strong> (Child 1, Child &amp; 2), "
            "<strong>Standalone</strong>"
        )
        self.assertEqual(result, expected)
        self.assertEqual(
            conditional_escape(result),
            expected,
        )

    def test_empty_project_list(self):
        entry = Mock()
        entry.projects.all.return_value = []
        self.assertEqual(GmoRegisterEntry.projects_formatted(entry), "")


class GmoRegisterEntryGenotypeDisplayTests(SimpleTestCase):
    def test_genotype_is_available_to_admin_as_a_property_value(self):
        entry = GmoRegisterEntry()
        model_admin = GmoRegisterEntryAdmin(GmoRegisterEntry, admin_site)

        self.assertIn("genotype_formatted", model_admin.list_display)
        with patch.object(
            GmoRegisterEntry,
            "content_object",
            new_callable=PropertyMock,
            return_value=OtherBacteriumStrain(genotype="Example genotype"),
        ):
            _, _, value = lookup_field("genotype_formatted", entry, model_admin)
        self.assertEqual(value, "Example genotype")

    def test_missing_content_or_genotype(self):
        for content_object in (None, object(), OtherBacteriumStrain(genotype="")):
            with self.subTest(content_object=content_object):
                entry = Mock(content_object=content_object)
                self.assertFalse(GmoRegisterEntry.genotype_formatted(entry))


class GmoRegisterExportTests(SimpleTestCase):
    def test_project_export_groups_full_titles_under_parent(self):
        resource = create_export_resource(GmoRegisterEntry)()
        parent = Project(id=1, title="Parent title")
        child1 = Project(id=2, title="First child", parent_project=parent)
        child2 = Project(id=3, title="Second child", parent_project=Project(id=1))
        standalone = Project(id=4, title="Standalone")
        entry = Mock()
        entry.projects.all.return_value = [parent, child1, child2, standalone]

        self.assertEqual(
            resource.dehydrate_projects_custom_field(entry),
            "Parent title (First child, Second child), Standalone",
        )
        entry.projects.all.return_value = []
        self.assertEqual(resource.dehydrate_projects_custom_field(entry), "")

    def test_exports_all_configured_custom_fields_in_order(self):
        resource = create_export_resource(GmoRegisterEntry)()

        self.assertEqual(
            resource.get_export_headers(),
            [
                "GVO-Bezeichnung",
                "GVO-RG",
                "Genotyp",
                "Erzeugt",
                "Entsorgt",
                "Empfängerorganismus",
                "Empfängerorganismus RG",
                "Vektor/en",
                "Nukleinsäure (Spender, RG, Reinheitsgrad)",
                "Projekt/e",
            ],
        )

    def test_custom_fields_format_related_values(self):
        resource = create_export_resource(GmoRegisterEntry)()
        feature = Mock(
            nuc_acid_risk=Mock(german_name="nicht bekannt"),
            nuc_acid_purity=Mock(german_name="synthetisch"),
        )
        feature.name = "AmpR"
        feature.donor_species_display_names.return_value = "Homo sapiens"
        sequence_features = Mock()
        sequence_features.filter.return_value = [feature]
        content_object = Mock(
            gmo_register_species=Mock(risk_group=2),
            all_instock_plasmids=[Mock(id=12), Mock(id=34)],
            gmo_register_sequence_features=sequence_features,
        )
        entry = Mock(
            content_object=content_object,
            parent_species="Homo sapiens",
        )

        self.assertEqual(
            resource.dehydrate_parent_species_custom_field(entry), "Homo sapiens"
        )
        self.assertEqual(
            resource.dehydrate_parent_species_risk_group_custom_field(entry), 2
        )
        self.assertEqual(resource.dehydrate_vectors_custom_field(entry), "12, 34")
        self.assertEqual(
            resource.dehydrate_nucleic_acid_custom_field(entry),
            "AmpR (Homo sapiens, nicht bekannt, synthetisch)",
        )


class OrganismEffectiveCreatedDateFilterTests(SimpleTestCase):
    def setUp(self):
        self.model_admin = Mock()
        self.model_admin.model = GmoRegisterEntry
        effective_queryset = Mock()
        effective_queryset.values_list.return_value = []
        self.model_admin.get_queryset.return_value = effective_queryset

    @patch("compliance.gmo_register.filters.timezone.localdate")
    def test_lookups_are_current_and_four_previous_years(self, localdate):
        localdate.return_value = date(2026, 12, 9)
        effective_filter = OrganismEffectiveCreatedDateFilter(
            request=None,
            params={},
            model=GmoRegisterEntry,
            model_admin=self.model_admin,
        )

        lookups = effective_filter.lookups(None, self.model_admin)

        self.assertEqual(
            lookups,
            (
                ("2026", "2026"),
                ("2025", "2025"),
                ("2024", "2024"),
                ("2023", "2023"),
                ("2022", "2022"),
            ),
        )

    def test_queryset_filters_explicit_and_fallback_dates(self):
        effective_filter = OrganismEffectiveCreatedDateFilter(
            request=None,
            params={"effective_created_date": "2026"},
            model=GmoRegisterEntry,
            model_admin=self.model_admin,
        )
        queryset = Mock()

        effective_filter.queryset(None, queryset)

        queryset.filter.assert_called_once()


class OrganismDestroyedDateFilterTests(SimpleTestCase):
    def setUp(self):
        self.model_admin = Mock()
        self.model_admin.model = GmoRegisterEntry

    def test_lookups_are_yes_and_no(self):
        destroyed_filter = OrganismDestroyedDateFilter(
            request=None,
            params={},
            model=GmoRegisterEntry,
            model_admin=self.model_admin,
        )

        self.assertEqual(
            destroyed_filter.lookups(None, self.model_admin),
            (("yes", "Yes"), ("no", "No")),
        )

    def test_queryset_filters_entries_with_destroyed_date(self):
        destroyed_filter = OrganismDestroyedDateFilter(
            request=None,
            params={"organism_destroyed": "yes"},
            model=GmoRegisterEntry,
            model_admin=self.model_admin,
        )
        queryset = Mock()

        destroyed_filter.queryset(None, queryset)

        queryset.filter.assert_called_once_with(organism_destroyed_date__isnull=False)

    def test_queryset_filters_entries_without_destroyed_date(self):
        destroyed_filter = OrganismDestroyedDateFilter(
            request=None,
            params={"organism_destroyed": "no"},
            model=GmoRegisterEntry,
            model_admin=self.model_admin,
        )
        queryset = Mock()

        destroyed_filter.queryset(None, queryset)

        queryset.filter.assert_called_once_with(organism_destroyed_date__isnull=True)


class FieldSpeciesQLFieldTests(SimpleTestCase):
    def test_lookup_uses_latin_and_common_names(self):
        field = FieldSpecies("organism", "show_for_cell_line")

        lookup = field.get_lookup([], "~", "human")
        lookup_text = str(lookup)

        self.assertIn("organism__latin_name__icontains", lookup_text)
        self.assertIn("organism__common_name__icontains", lookup_text)
        self.assertNotIn("name_for_search", lookup_text)
        self.assertEqual(field.get_lookup_name(), "organism__latin_name")


class GmoRegisterEntryQLDateFieldTests(SimpleTestCase):
    def test_effective_created_date_lookup_includes_fallback(self):
        field = GmoRegisterEntryEffectiveCreatedDateField()
        lookup = field.get_lookup([], "=", "2026-12-09")

        self.assertEqual(field.name, "organism_created_date")
        lookup_text = str(lookup)
        self.assertIn("organism_created_date", lookup_text)
        self.assertIn("created_date_time__date", lookup_text)
        self.assertIn("2026", lookup_text)


def _make_species(latin_name="Homo sapiens", **kwargs):
    defaults = {"latin_name": latin_name, "risk_group": 1}
    defaults.update(kwargs)
    return Species.objects.create(**defaults)


def _make_sequence_feature(name="GFP", common_feature=True, **kwargs):
    purity = NucleicAcidPurity.objects.create(
        english_name="Total RNA", german_name="Gesamt-RNA"
    )
    risk = NucleicAcidRisk.objects.create(english_name="Low", german_name="Niedrig")
    feat = SequenceFeature.objects.create(
        name=name,
        nuc_acid_purity=purity,
        nuc_acid_risk=risk,
        common_feature=common_feature,
        **kwargs,
    )
    return feat


def _excel_bytes(header_row, data_rows, skip_first_row=True):
    """Build an in-memory Excel file with an optional blank first row."""
    wb = Workbook()
    ws = wb.active
    if skip_first_row:
        ws.append([])
    ws.append(header_row)
    for row in data_rows:
        ws.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf


class NucleicAcidPurityModelTest(FastTenantTestCase):
    def test_creation_and_str(self):
        obj = NucleicAcidPurity.objects.create(
            english_name="Genomic DNA", german_name="Genomische DNA"
        )
        self.assertEqual(str(obj), "Genomic DNA")


class NucleicAcidRiskModelTest(FastTenantTestCase):
    def test_creation_and_str(self):
        obj = NucleicAcidRisk.objects.create(english_name="High", german_name="Hoch")
        self.assertEqual(str(obj), "High")


class GenTechMethodModelTest(FastTenantTestCase):
    def test_creation_and_str(self):
        obj = GenTechMethod.objects.create(
            english_name="CRISPR-Cas9", german_name="CRISPR-Cas9"
        )
        self.assertEqual(str(obj), "CRISPR-Cas9")


class ZkbsPlasmidModelTest(FastTenantTestCase):
    def setUp(self):
        self.plasmid = ZkbsPlasmid.objects.create(
            name="pUC19", source="ATCC", purpose="Cloning vector"
        )

    def test_creation(self):
        self.assertEqual(self.plasmid.name, "pUC19")

    def test_str_representation(self):
        self.assertEqual(str(self.plasmid), "pUC19")

    def test_description_defaults_to_empty(self):
        self.assertEqual(self.plasmid.description, "")


class ZkbsOncogeneModelTest(FastTenantTestCase):
    def setUp(self):
        self.oncogene = ZkbsOncogene.objects.create(
            name="KRAS",
            synonym="Ki-ras",
            species="Homo sapiens",
            risk_potential="Medium",
            reference="",
            additional_measures=False,
        )

    def test_creation(self):
        self.assertEqual(self.oncogene.name, "KRAS")

    def test_str_representation(self):
        self.assertEqual(str(self.oncogene), "KRAS")


class ZkbsCellLineModelTest(FastTenantTestCase):
    def setUp(self):
        self.cell_line = ZkbsCellLine.objects.create(
            name="HeLa",
            synonym="",
            organism="Homo sapiens",
            risk_potential="2",
            origin="",
            virus="",
            genetically_modified=False,
        )

    def test_creation(self):
        self.assertEqual(self.cell_line.name, "HeLa")

    def test_str_representation(self):
        self.assertEqual(str(self.cell_line), "HeLa")

    def test_genetically_modified_stored(self):
        self.assertFalse(self.cell_line.genetically_modified)


class ParentSpeciesAnnotationTest(FastTenantTestCase):
    def test_annotates_string_species_fields(self):
        cell_line = ZkbsCellLine.objects.create(
            name="HeLa",
            synonym="",
            organism="Homo sapiens",
            risk_potential="2",
            origin="",
            virus="",
            genetically_modified=False,
        )
        entry = GmoRegisterEntry.objects.create(
            content_type=ContentType.objects.get_for_model(cell_line),
            object_id=cell_line.pk,
        )

        annotated_entry = annotate_queryset_with_parent_species(
            GmoRegisterEntry.objects.filter(pk=entry.pk)
        ).get()

        self.assertEqual(annotated_entry.parent_species, "Homo sapiens")

    def test_annotates_related_species_fields(self):
        user = User.objects.create_user(email="species-owner@example.com")
        species = _make_species()
        strain = OtherBacteriumStrain.objects.create(
            name="Test strain",
            species=species,
            created_by=user,
        )
        entry = GmoRegisterEntry.objects.create(
            content_type=ContentType.objects.get_for_model(strain),
            object_id=strain.pk,
        )

        annotated_entry = annotate_queryset_with_parent_species(
            GmoRegisterEntry.objects.filter(pk=entry.pk)
        ).get()

        self.assertEqual(annotated_entry.parent_species, "Homo sapiens")

    def test_annotates_choice_species_display_value(self):
        strain = WormStrain.objects.create(
            name="N2",
            organism="celegans",
            created_by=User.objects.create_user(email="worm-owner@example.com"),
        )
        entry = GmoRegisterEntry.objects.create(
            content_type=ContentType.objects.get_for_model(strain),
            object_id=strain.pk,
        )

        annotated_entry = annotate_queryset_with_parent_species(
            GmoRegisterEntry.objects.filter(pk=entry.pk)
        ).get()

        self.assertEqual(
            annotated_entry.parent_species,
            "Caenorhabditis elegans",
        )


class GmoRegisterEntryAdminQuerysetTest(FastTenantTestCase):
    def test_projects_are_prefetched_for_list_display(self):
        cell_line = ZkbsCellLine.objects.create(
            name="HeLa",
            synonym="",
            organism="Homo sapiens",
            risk_potential="2",
            origin="",
            virus="",
            genetically_modified=False,
        )
        project = Project.objects.create(
            title="Optimization project",
            short_title="OPT",
            short_title_english="Optimization project",
        )
        child = Project.objects.create(
            title="Child project",
            short_title="Child",
            short_title_english="Child project",
            parent_project=project,
        )
        entry = GmoRegisterEntry.objects.create(content_object=cell_line)
        entry.projects.add(project, child)

        queryset = GmoRegisterEntryAdmin(GmoRegisterEntry, admin_site).get_queryset(
            request=None
        )
        loaded_entry = queryset.get(pk=entry.pk)

        with self.assertNumQueries(0):
            self.assertEqual(
                loaded_entry.projects_formatted(),
                "<strong>Optimization project</strong> (Child project)",
            )
            self.assertEqual(
                create_export_resource(
                    GmoRegisterEntry
                )().dehydrate_projects_custom_field(loaded_entry),
                "Optimization project (Child project)",
            )


class SpeciesModelTest(FastTenantTestCase):
    def setUp(self):
        self.species = _make_species()

    def test_creation(self):
        self.assertEqual(self.species.latin_name, "Homo sapiens")

    def test_str_with_risk_group(self):
        self.assertEqual(str(self.species), "Homo sapiens - RG 1")

    def test_str_without_risk_group(self):
        s = Species.objects.create(common_name="No risk group", risk_group=None)
        self.assertEqual(str(s), "No risk group")

    def test_display_name_returns_latin_name_when_set(self):
        self.assertEqual(self.species.display_name, "Homo sapiens")

    def test_display_name_returns_common_name_when_no_latin(self):
        s = Species.objects.create(common_name="Mouse", risk_group=1)
        self.assertEqual(s.display_name, "Mouse")

    @skip("name_for_search field no longer exists in Species model")
    def test_name_for_search_set_to_latin_name_on_save(self):
        pass

    @skip("name_for_search field no longer exists in Species model")
    def test_name_for_search_falls_back_to_common_name(self):
        pass

    def test_latin_name_stripped_on_save(self):
        s = _make_species(latin_name="  Drosophila melanogaster  ")
        s.refresh_from_db()
        self.assertEqual(s.latin_name, "Drosophila melanogaster")

    def test_common_name_stripped_on_save(self):
        s = Species.objects.create(
            latin_name="", common_name="  fruit fly  ", risk_group=1
        )
        s.refresh_from_db()
        self.assertEqual(s.common_name, "fruit fly")

    def test_show_in_cell_line_collection_defaults_to_false(self):
        self.assertFalse(self.species.show_for_cell_line)

    @skip("name_for_search field no longer exists in Species model")
    def test_name_for_search_is_unique(self):
        pass

    def test_clean_raises_when_neither_name_set(self):
        s = Species(risk_group=1)
        with self.assertRaises(ValidationError):
            s.clean()

    def test_clean_passes_with_latin_name(self):
        s = Species(latin_name="Caenorhabditis elegans", risk_group=1)
        try:
            s.clean()
        except ValidationError:
            self.fail("clean() raised unexpectedly")

    def test_clean_passes_with_common_name_only(self):
        s = Species(common_name="Nematode", risk_group=1)
        try:
            s.clean()
        except ValidationError:
            self.fail("clean() raised unexpectedly")

    def test_clean_raises_on_duplicate_unified_name_when_updating(self):
        _make_species(latin_name="Streptomyces scabiei", risk_group=1)
        existing = _make_species(latin_name="Other thing", risk_group=1)
        existing.latin_name = "Streptomyces scabiei"
        with self.assertRaises(ValidationError):
            existing.clean()

    def test_clean_raises_on_duplicate_latin_name_when_both_names_are_set(self):
        _make_species(latin_name="Streptomyces scabiei", risk_group=1)
        existing = _make_species(
            latin_name="Other thing", common_name="Other thing", risk_group=1
        )
        existing.latin_name = "Streptomyces scabiei"
        existing.common_name = "Something else"
        with self.assertRaises(ValidationError):
            existing.clean()


class SequenceFeatureModelTest(FastTenantTestCase):
    def setUp(self):
        self.feat = _make_sequence_feature(name="AmpR", common_feature=True)

    def test_get_gmo_register_sequence_features_batches_entries(self):
        first_species = _make_species(latin_name="First species")
        second_species = _make_species(latin_name="Second species")
        first_feature = _make_sequence_feature(name="First feature")
        second_feature = _make_sequence_feature(name="Second feature")

        first_entry = GmoRegisterEntry.objects.create(content_object=first_species)
        first_entry.sequence_features.add(first_feature)
        second_entry = GmoRegisterEntry.objects.create(content_object=second_species)
        second_entry.sequence_features.add(first_feature, second_feature)

        combined = get_gmo_register_sequence_features(
            [first_species, second_species, first_species]
        )

        self.assertQuerySetEqual(
            combined,
            [first_feature, second_feature],
            ordered=True,
        )

    def test_get_gmo_register_sequence_features_includes_direct_object_features(self):
        oligo_feature = _make_sequence_feature(name="Oligo feature")
        entry_feature = _make_sequence_feature(name="Entry feature")
        species = _make_species(latin_name="Direct feature species")
        user = User.objects.create_user(
            email="direct-feature@example.com",
            password="password",
        )
        oligo = Oligo.objects.create(
            name="Direct feature oligo",
            sequence="ATGCGATCG",
            us_e="PCR",
            created_by=user,
        )
        oligo.sequence_features.add(oligo_feature)

        entry = GmoRegisterEntry.objects.create(content_object=species)
        entry.sequence_features.add(entry_feature)

        combined = get_gmo_register_sequence_features([oligo, species])

        self.assertQuerySetEqual(
            combined,
            [entry_feature, oligo_feature],
            ordered=True,
        )

    def test_creation(self):
        self.assertEqual(self.feat.name, "AmpR")

    def test_str_common_feature(self):
        self.assertEqual(str(self.feat), "AmpR")

    def test_str_non_common_feature_includes_species(self):
        species = _make_species(latin_name="Aequorea victoria")
        feat = _make_sequence_feature(name="GFP-noncommon", common_feature=False)
        feat.donor_organism.add(species)
        self.assertEqual(str(feat), "GFP-noncommon - Aequorea victoria")

    def test_str_non_common_feature_without_donor_returns_name(self):
        feat = _make_sequence_feature(name="NoDonor", common_feature=False)
        self.assertEqual(str(feat), "NoDonor")

    def test_name_stripped_on_save(self):
        feat = _make_sequence_feature(name="  KanR  ", common_feature=True)
        feat.refresh_from_db()
        self.assertEqual(feat.name, "KanR")

    def test_get_donor_species_risk_groups_empty_when_no_donor(self):
        self.assertEqual(self.feat.donor_species_risk_groups(), "")

    def test_get_donor_species_max_risk_group_zero_when_no_donor(self):
        self.assertEqual(self.feat.donor_species_max_risk_group(), 0)

    def test_get_donor_species_risk_groups_with_donor(self):
        species = _make_species(latin_name="Escherichia coli", risk_group=1)
        self.feat.donor_organism.add(species)
        self.assertEqual(self.feat.donor_species_risk_groups(), "1")

    def test_get_donor_species_max_risk_group_with_donor(self):
        species = _make_species(latin_name="Escherichia coli K12", risk_group=1)
        self.feat.donor_organism.add(species)
        self.assertEqual(self.feat.donor_species_max_risk_group(), 1)


class SequenceFeatureAliasModelTest(FastTenantTestCase):
    def setUp(self):
        self.feat = _make_sequence_feature(name="GFP-alias-test", common_feature=True)
        self.alias = SequenceFeatureAlias.objects.create(
            label="egfp", sequence_feature=self.feat
        )

    def test_creation(self):
        self.assertEqual(self.alias.label, "egfp")

    def test_str_representation(self):
        self.assertEqual(str(self.alias), "egfp")

    def test_label_stripped_on_save(self):
        alias = SequenceFeatureAlias.objects.create(
            label="  gfp2  ", sequence_feature=self.feat
        )
        alias.refresh_from_db()
        self.assertEqual(alias.label, "gfp2")

    def test_label_is_unique(self):
        from django.db import IntegrityError

        with self.assertRaises(IntegrityError):
            SequenceFeatureAlias.objects.create(
                label="egfp", sequence_feature=self.feat
            )


class ProjectModelTest(FastTenantTestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="projtest@example.com", password="password"
        )
        self.project = Project.objects.create(
            title="Investigation of something",
            short_title="Inv Study",
            short_title_english="Inv Study",
            safety_level=1,
            beginning_work_date=date(2024, 1, 1),
        )
        self.project.project_leader.add(self.user)

    def test_creation(self):
        self.assertEqual(self.project.short_title_english, "Inv Study")

    def test_str_representation(self):
        self.assertEqual(str(self.project), "Inv Study")

    def test_short_title_stripped_on_save(self):
        p = Project.objects.create(
            title="Title",
            short_title="  Trimmed  ",
            short_title_english="  TrimmedEn  ",
            safety_level=1,
            beginning_work_date=date(2024, 1, 1),
        )
        p.refresh_from_db()
        self.assertEqual(p.short_title, "Trimmed")
        self.assertEqual(p.short_title_english, "TrimmedEn")

    def test_parent_project_nullable(self):
        self.assertIsNone(self.project.parent_project)

    def test_end_work_date_nullable(self):
        self.assertIsNone(self.project.end_work_date)

    def test_clean_raises_on_double_quotes_in_short_title(self):
        self.project.short_title = 'Bad "title"'
        with self.assertRaises(ValidationError) as ctx:
            self.project.clean()
        self.assertIn("short_title", ctx.exception.message_dict)

    def test_clean_raises_on_double_quotes_in_short_title_english(self):
        self.project.short_title_english = 'Bad "title"'
        with self.assertRaises(ValidationError) as ctx:
            self.project.clean()
        self.assertIn("short_title", ctx.exception.message_dict)

    def test_clean_passes_with_no_air_quotes(self):
        self.project.short_title = "Normal title"
        self.project.short_title_english = "Normal title"
        try:
            self.project.clean()
        except ValidationError:
            self.fail("clean() raised unexpectedly")


class HeaderModelTest(FastTenantTestCase):
    def setUp(self):
        self.header = Header.objects.create(
            operator="Lab Institute",
            address="123 Science St",
            name_biosafety_officer="Dr. Safety",
            s1_approval_file_num="S1-001",
            s1_approval_date=date(2020, 1, 1),
            s2_approval_file_num="S2-001",
            s2_approval_date=date(2020, 6, 1),
        )

    def test_creation(self):
        self.assertEqual(self.header.operator, "Lab Institute")

    def test_str_representation(self):
        self.assertEqual(str(self.header), "Lab Institute")


_CELLLINE_HEADER = [
    "Name",
    "Synonym",
    "Risikogruppe",
    "Spezies/Organismus",
    "Gewebe",
    "Virus",
    "gentechnisch verändert",
]


class UpdateZkbsCellLinesTest(FastTenantTestCase):
    def _make_excel(self, data_rows):
        return _excel_bytes(_CELLLINE_HEADER, data_rows)

    def test_creates_new_cell_line(self):
        excel = self._make_excel(
            [["Vero", "Vero cells", "1", "Cercopithecus aethiops", "kidney", "", None]]
        )
        update_zkbs_celllines(excel)
        self.assertEqual(ZkbsCellLine.objects.filter(name="Vero").count(), 1)

    def test_genetically_modified_ja_maps_to_true(self):
        excel = self._make_excel(
            [["CHO-K1", "", "1", "Cricetulus griseus", "", "", "Ja"]]
        )
        update_zkbs_celllines(excel)
        obj = ZkbsCellLine.objects.get(name="CHO-K1")
        self.assertTrue(obj.genetically_modified)

    def test_genetically_modified_non_ja_maps_to_false(self):
        excel = self._make_excel(
            [["CHO-wt", "", "1", "Cricetulus griseus", "", "", None]]
        )
        update_zkbs_celllines(excel)
        obj = ZkbsCellLine.objects.get(name="CHO-wt")
        self.assertFalse(obj.genetically_modified)

    def test_updates_existing_cell_line(self):
        ZkbsCellLine.objects.create(
            name="HEK293",
            synonym="",
            organism="old",
            risk_potential="1",
            origin="",
            virus="",
            genetically_modified=False,
        )
        excel = self._make_excel(
            [["HEK293", "HEK-293", "2", "Homo sapiens", "kidney", "", None]]
        )
        update_zkbs_celllines(excel)
        obj = ZkbsCellLine.objects.get(name="HEK293")
        self.assertEqual(obj.organism, "Homo sapiens")
        self.assertEqual(obj.synonym, "HEK-293")

    def test_returns_error_on_bad_headers(self):
        excel = _excel_bytes(["Wrong", "Headers"], [])
        errors = update_zkbs_celllines(excel)
        self.assertGreater(len(errors), 0)

    def test_returns_error_on_non_excel_file(self):
        fake = io.BytesIO(b"not an excel file")
        errors = update_zkbs_celllines(fake)
        self.assertGreater(len(errors), 0)


_PLASMID_HEADER = ["Name", "Funktion", "Herkunft", "AZ ZKBS", "Kurzbeschreibung"]


class UpdateZkbsPlasmidsTest(FastTenantTestCase):
    def _make_excel(self, data_rows):
        return _excel_bytes(_PLASMID_HEADER, data_rows)

    def test_creates_new_plasmid(self):
        excel = self._make_excel(
            [["pBR322", "Cloning", "ATCC", "AZ-1", "Classic vector"]]
        )
        update_zkbs_plasmids(excel)
        self.assertEqual(ZkbsPlasmid.objects.filter(name="pBR322").count(), 1)

    def test_correct_fields_mapped(self):
        excel = self._make_excel(
            [["pACYC184", "Dual selection", "NEB", "AZ-2", "Description text"]]
        )
        update_zkbs_plasmids(excel)
        obj = ZkbsPlasmid.objects.get(name="pACYC184")
        self.assertEqual(obj.purpose, "Dual selection")
        self.assertEqual(obj.source, "NEB")
        self.assertEqual(obj.description, "Description text")

    def test_updates_existing_plasmid(self):
        ZkbsPlasmid.objects.create(
            name="pUC19", source="old source", purpose="old purpose"
        )
        excel = self._make_excel(
            [["pUC19", "New purpose", "New source", "AZ-3", "New desc"]]
        )
        update_zkbs_plasmids(excel)
        obj = ZkbsPlasmid.objects.get(name="pUC19")
        self.assertEqual(obj.source, "New source")
        self.assertEqual(obj.purpose, "New purpose")

    def test_returns_error_on_bad_headers(self):
        excel = _excel_bytes(["Bad", "Headers"], [])
        errors = update_zkbs_plasmids(excel)
        self.assertGreater(len(errors), 0)

    def test_returns_error_on_non_excel_file(self):
        fake = io.BytesIO(b"not an excel file")
        errors = update_zkbs_plasmids(fake)
        self.assertGreater(len(errors), 0)


_ONCOGENE_HEADER = [
    "Eintragdatum",
    "Gen/Nukleinsäure",
    "Synonym",
    "Spezies",
    "Bewertung",
    "Literatur",
    "zusätzliche Maßnahmen",
]


class UpdateZkbsOncogenesTest(FastTenantTestCase):
    def _make_excel(self, data_rows):
        return _excel_bytes(_ONCOGENE_HEADER, data_rows)

    def test_creates_new_oncogene(self):
        excel = self._make_excel(
            [["2024-01-01", "MYC", "c-MYC", "Homo sapiens", "High", "Smith 2000", None]]
        )
        update_zkbs_oncogenes(excel)
        self.assertEqual(ZkbsOncogene.objects.filter(name="MYC").count(), 1)

    def test_additional_measures_ja_maps_to_true(self):
        excel = self._make_excel(
            [["2024-01-01", "RAS", "", "Homo sapiens", "High", "", "Ja"]]
        )
        update_zkbs_oncogenes(excel)
        obj = ZkbsOncogene.objects.get(name="RAS")
        self.assertTrue(obj.additional_measures)

    def test_additional_measures_non_ja_maps_to_false(self):
        excel = self._make_excel(
            [["2024-01-01", "BCL2", "", "Homo sapiens", "Low", "", None]]
        )
        update_zkbs_oncogenes(excel)
        obj = ZkbsOncogene.objects.get(name="BCL2")
        self.assertFalse(obj.additional_measures)

    def test_asterisks_stripped_from_name(self):
        excel = self._make_excel(
            [["2024-01-01", "TP53*", "", "Homo sapiens", "High", "", None]]
        )
        update_zkbs_oncogenes(excel)
        self.assertEqual(ZkbsOncogene.objects.filter(name="TP53").count(), 1)
        self.assertEqual(ZkbsOncogene.objects.filter(name="TP53*").count(), 0)

    def test_updates_existing_oncogene(self):
        ZkbsOncogene.objects.create(
            name="BRCA1",
            synonym="",
            species="old",
            risk_potential="Low",
            reference="",
            additional_measures=False,
        )
        excel = self._make_excel(
            [
                [
                    "2024-01-01",
                    "BRCA1",
                    "BRCA-1",
                    "Homo sapiens",
                    "High",
                    "Jones 2001",
                    None,
                ]
            ]
        )
        update_zkbs_oncogenes(excel)
        obj = ZkbsOncogene.objects.get(name="BRCA1")
        self.assertEqual(obj.species, "Homo sapiens")
        self.assertEqual(obj.synonym, "BRCA-1")

    def test_returns_error_on_bad_headers(self):
        excel = _excel_bytes(["Bad", "Headers"], [])
        errors = update_zkbs_oncogenes(excel)
        self.assertGreater(len(errors), 0)

    def test_returns_error_on_non_excel_file(self):
        fake = io.BytesIO(b"not an excel file")
        errors = update_zkbs_oncogenes(fake)
        self.assertGreater(len(errors), 0)

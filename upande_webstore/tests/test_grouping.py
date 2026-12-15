from unittest.mock import patch

import frappe
from frappe.tests import UnitTestCase

from upande_webstore.services import grouping


def _cfg(by_crop=True, by_color=True):
	crops = [
		frappe._dict(value="Standard Roses", label="Standard"),
		frappe._dict(value="Spray Roses", label="Spray"),
	]
	return frappe._dict(
		by_crop=by_crop, crops=crops if by_crop else [], by_color=by_color, color_field="custom_color"
	)


PRODUCTS = [
	{"item": "Aqua", "category": "Standard Roses - Premium"},
	{"item": "Wham", "category": "Standard Roses - Intermediate"},
	{"item": "Babe", "category": "Spray Roses - Garden"},
	{"item": "Plain", "category": "Standard Roses - Premium"},
]
CROP_OF = {
	"Standard Roses - Premium": "Standard Roses",
	"Standard Roses - Intermediate": "Standard Roses",
	"Spray Roses - Garden": "Spray Roses",
}
COLORS = {"Aqua": "Pink", "Wham": "Red", "Babe": "Pink"}


class TestGrouping(UnitTestCase):
	def _group(self, **cfg):
		with (
			patch.object(grouping, "config", return_value=_cfg(**cfg)),
			patch.object(grouping, "crop_of_category", return_value=CROP_OF),
			patch.object(grouping, "colors_of", return_value=COLORS if cfg.get("by_color", True) else {}),
		):
			return grouping.group([dict(p) for p in PRODUCTS])

	def test_both_crops_each_by_colour(self):
		groups = self._group()
		self.assertEqual([g["label"] for g in groups], ["Standard", "Spray"])
		standard = {c["label"]: [p["item"] for p in c["products"]] for c in groups[0]["colors"]}
		self.assertEqual(standard, {"Pink": ["Aqua"], "Red": ["Wham"], grouping.OTHER: ["Plain"]})
		# a product with no colour comes last
		self.assertEqual(groups[0]["colors"][-1]["label"], grouping.OTHER)

	def test_crops_without_colours(self):
		groups = self._group(by_color=False)
		self.assertEqual([len(g["colors"][0]["products"]) for g in groups], [3, 1])
		self.assertIsNone(groups[0]["colors"][0]["label"])

	def test_colours_without_crops(self):
		groups = self._group(by_crop=False)
		self.assertEqual(len(groups), 1)
		self.assertIsNone(groups[0]["label"])
		self.assertEqual([c["label"] for c in groups[0]["colors"]], ["Pink", "Red", grouping.OTHER])

	def test_only_published_crops_are_in_the_catalogue(self):
		with (
			patch.object(grouping, "config", return_value=_cfg()),
			patch.object(grouping, "crop_of_category", return_value=CROP_OF),
		):
			self.assertEqual(
				sorted(grouping.categories_for("Standard Roses")),
				["Standard Roses - Intermediate", "Standard Roses - Premium"],
			)
		with patch.object(grouping, "config", return_value=_cfg(by_crop=False)):
			self.assertIsNone(grouping.categories_for())

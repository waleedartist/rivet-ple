"""Standalone IFC4 model. Coordinates and dimensions in millimetres."""
import math
import sys
from pathlib import Path

import ifcopenshell
import numpy as np
from ifcopenshell.api import aggregate, context, geometry, pset, root, spatial, unit

model = ifcopenshell.file(schema="IFC4")


def entity(kind, name):
    return root.create_entity(model, ifc_class=kind, name=name)


project = entity("IfcProject", "Project")
unit.assign_unit(model, units=[
    unit.add_si_unit(model, unit_type="LENGTHUNIT", prefix="MILLI"),
    unit.add_si_unit(model, unit_type="AREAUNIT"),
    unit.add_si_unit(model, unit_type="VOLUMEUNIT"),
])
parent = context.add_context(model, context_type="Model")
body = context.add_context(model, context_type="Model", context_identifier="Body",
                           target_view="MODEL_VIEW", parent=parent)
site = entity("IfcSite", "Site")
building = entity("IfcBuilding", "Building")


def attach(parent, child):
    aggregate.assign_object(model, products=[child], relating_object=parent)
    geometry.edit_object_placement(model, product=child)
    return child


attach(project, site)
attach(site, building)
storey = attach(building, entity("IfcBuildingStorey", "Level 0"))
storey.Elevation = 0.0


def box(kind, name, x, y, z, width, depth, height, angle=0, level=storey):
    """Bottom centre in world coordinates. Angle in degrees about Z."""
    if min(width, depth, height) <= 0 or not all(map(math.isfinite, (
            x, y, z, width, depth, height, angle))):
        raise ValueError("Expected finite coordinates and positive dimensions")
    product = entity(kind, name)
    spatial.assign_container(model, products=[product], relating_structure=level)
    profile = model.create_entity("IfcRectangleProfileDef", ProfileType="AREA",
                                  XDim=float(width), YDim=float(depth))
    rep = geometry.add_profile_representation(model, context=body, profile=profile,
                                              depth=height / 1000)
    geometry.assign_representation(model, product=product, representation=rep)
    matrix = np.eye(4)
    c, s = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    matrix[:2, :2] = [[c, -s], [s, c]]
    matrix[:3, 3] = np.array([x, y, z]) / 1000
    geometry.edit_object_placement(model, product=product, matrix=matrix, is_si=True)
    return product


def properties(product, name, values):
    group = pset.add_pset(model, product=product, name=name)
    pset.edit_pset(model, pset=group, properties=dict(values))


# Project-specific geometry follows.

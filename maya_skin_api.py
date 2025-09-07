"""
A module for handling skin clusters in Autodesk Maya using the Maya Python API 2.0.

This module provides functionalities to get, set, bind, transfer, and copy skin weights,
as well as to serialize and deserialize skin data to and from JSON files. It also includes
utilities for calculating closest points on triangles and barycentric coordinates,
which are useful for transferring skin weights between different geometries.

Writer: peckpeckpeckpeckpeck@gmail.com
"""

from typing import Union
import json
from dataclasses import dataclass
import numpy as np
from pathlib import Path
from functools import wraps
import time

import maya.api.OpenMaya as om2
import maya.api.OpenMayaAnim as oma2

import maya.cmds as mc


def timer(func: callable):
    """
    A decorator that measures and prints the execution time of the wrapped function.

    The decorator calculates the elapsed time in hours, minutes, and seconds,
    and prints it in the format `HH:MM:SS.SS` after the wrapped function completes.
    It also ensures that the wrapped function's signature and behavior remain unchanged.

    Example:
        @timer
        def example_function():
            time.sleep(2)

        example_function()
        # Output: Elapsed time: 00:00:02.00
    """

    @wraps(func)
    def wrapper(*args, **kwargs):
        start_time = time.time()
        return_values = func(*args, **kwargs)
        end_time = time.time()
        hours, rem = divmod(end_time - start_time, 3600)
        minutes, seconds = divmod(rem, 60)

        print(f"{func.__name__}: {int(hours):0>2}:{int(minutes):0>2}:{seconds:05.2f}")

        return return_values

    return wrapper


@dataclass
class Skin:
    """Data class representing skin cluster data."""

    name: str
    input_geometry: str
    output_geometry: str
    influence_objects: str
    weights: list
    blend_weights: list
    skinning_method: int
    points: list[float]
    triangles: list[int]

    @classmethod
    def from_dict(cls, skin_dict: dict) -> "Skin":
        return Skin(
            name=skin_dict["name"],
            input_geometry=skin_dict["input_geometry"],
            output_geometry=skin_dict["output_geometry"],
            influence_objects=skin_dict["influence_objects"],
            weights=skin_dict["weights"],
            blend_weights=skin_dict["blend_weights"],
            skinning_method=skin_dict["skinning_method"],
            points=skin_dict["points"],
            triangles=skin_dict["triangles"],
        )


def get_related_skin(name) -> Union[str, None]:
    """Gets the first skin cluster connected to the given geometry name."""
    histories = mc.listHistory(name)

    if not histories:
        return

    for his in histories:
        if mc.nodeType(his) == "skinCluster":
            return his


def get_skin_data(skin_name: str) -> Skin:
    """
    Gets the skin data of the given skin cluster's name.

    Args:
        skin_name (str): The name of the skin cluster.

    Returns:
        Skin: An instance of the Skin class containing skin data.
    """
    sel_list: om2.MSelectionList = om2.MSelectionList()
    sel_list.add(skin_name)

    mobj: om2.MObject = sel_list.getDependNode(0)
    mfn_skin: oma2.MFnSkinCluster = oma2.MFnSkinCluster(mobj)

    i_geoms = mfn_skin.getInputGeometry()
    i_geom_name = om2.MDagPath.getAPathTo(i_geoms[0]).partialPathName()

    o_geoms = mfn_skin.getOutputGeometry()
    o_geom_path: om2.MDagPath = om2.MDagPath.getAPathTo(o_geoms[0])
    o_geom_name = o_geom_path.partialPathName()

    inf_objs = [i.partialPathName() for i in mfn_skin.influenceObjects()]

    compo_type = "vtx"
    if o_geom_path.apiType() in (om2.MFn.kNurbsSurface, om2.MFn.kNurbsCurve):
        compo_type = "cv"

    compos = om2.MGlobal.getSelectionListByName(f"{o_geom_name}.{compo_type}[*]").getComponent(0)[1]

    weights, _ = mfn_skin.getWeights(o_geom_path, compos)
    weights = list(weights)

    blend_weights_array = mfn_skin.getBlendWeights(o_geom_path, compos)

    blend_weights = []
    if any(blend_weights_array):
        blend_weights = list(blend_weights_array)

    attr: om2.MPlug = mfn_skin.findPlug("skinningMethod", False)
    skinning_method = attr.asShort()

    triangles = []
    points = []
    if o_geom_path.apiType() == om2.MFn.kMesh:
        _, triangles = om2.MFnMesh(o_geom_path).getTriangles()
        triangles = list(triangles)

        P: om2.MPoint
        for P in om2.MFnMesh(o_geom_path).getPoints():
            points += [P.x, P.y, P.z]

    return Skin(
        name=skin_name,
        input_geometry=i_geom_name,
        output_geometry=o_geom_name,
        influence_objects=inf_objs,
        weights=weights,
        blend_weights=blend_weights,
        skinning_method=skinning_method,
        triangles=triangles,
        points=points,
    )


def set_skin(skin: Skin, skin_name: str):
    """Sets the skin data to the given skin cluster's name."""
    sel_list: om2.MSelectionList = om2.MSelectionList()
    sel_list.add(skin_name)

    skin_mobj = sel_list.getDependNode(0)
    skin_mfn: oma2.MFnSkinCluster = oma2.MFnSkinCluster(skin_mobj)

    inf_paths = skin_mfn.influenceObjects()
    inf_count = len(inf_paths)

    if len(skin.influence_objects) != inf_count:
        raise ValueError("Number of influence objects don't match")

    o_geom_str = mc.listConnections(f"{skin_name}.og[0]", d=True, s=False)[0]
    sel_list.add(o_geom_str)
    o_geom: om2.MDagPath = sel_list.getDagPath(1)

    compo_type = "vtx"
    if o_geom.apiType() in (om2.MFn.kNurbsSurface, om2.MFn.kNurbsCurve):
        compo_type = "cv"

    sel_compos: om2.MSelectionList = om2.MGlobal.getSelectionListByName(
        f"{o_geom.fullPathName()}.{compo_type}[*]"
    )
    compos: om2.MObject = sel_compos.getComponent(0)[1]

    inf_indices: om2.MDoubleArray = om2.MIntArray()
    for ix in range(inf_count):
        inf_indices.append(ix)

    weights: om2.MDoubleArray = om2.MDoubleArray()
    for val in skin.weights:
        weights.append(val)

    skin_mfn.setWeights(o_geom, compos, inf_indices, weights, False)

    if skin.blend_weights:
        blend_weights: om2.MDoubleArray = om2.MDoubleArray()
        for val in skin.blend_weights:
            blend_weights.append(val)

        skin_mfn.setBlendWeights(o_geom, compos, blend_weights)

    mc.setAttr("{}.skm".format(skin_mfn.name()), skin.skinning_method)

    return True


def bind_skin(skin: Skin) -> str:
    """Binds the skin data to the given geometry and returns the skin cluster name."""
    geom = skin.output_geometry

    o_skin = get_related_skin(geom)
    if o_skin:
        mc.skinCluster(o_skin, e=True, ub=True)

    skin_name = mc.skinCluster(skin.influence_objects + [geom], tsb=True, n=skin.name)[0]

    set_skin(skin, skin_name)

    return skin_name


@timer
def transfer_skin(skin: Skin, geom: str):
    """Transfers the skin data to the given geometry."""
    o_skin = get_related_skin(geom)
    if o_skin:
        mc.skinCluster(o_skin, e=True, ub=True)

    skin_name = mc.skinCluster(skin.influence_objects + [geom], tsb=True, n=f"{geom}_skinCluster")[
        0
    ]

    skin.weights = get_weights_from_closest_points(skin, geom)

    skin.output_geometry = geom

    set_skin(skin, skin_name)


def copy_weight_by_vertex_id():
    source_geom, target_geom = mc.ls(sl=True)

    source_skin = get_skin_data(get_related_skin(source_geom))

    target_geom_shape = mc.listRelatives(target_geom, s=True)[0]
    source_skin.output_geometry = target_geom_shape
    bind_skin(source_skin)


def dump_to_file(data: Skin, file_path: Union[Path, str]):
    """Dumps the skin data to a JSON file."""
    if isinstance(file_path, str):
        file_path = Path(file_path)

    serialize = lambda i: json.dumps(i, separators=", ")

    file_content = "{\n"

    file_content += f'    "name": "{data.name}",\n'
    file_content += f'    "input_geometry": "{data.input_geometry}",\n'
    file_content += f'    "output_geometry": "{data.output_geometry}",\n'
    file_content += f'    "influence_objects": {serialize(data.influence_objects)},\n'
    file_content += f'    "weights": {serialize(data.weights)},\n'
    file_content += f'    "blend_weights": {serialize(data.blend_weights)},\n'
    file_content += f'    "skinning_method": {serialize(data.skinning_method)},\n'
    file_content += f'    "triangles": {serialize(data.triangles)},\n'
    file_content += f'    "points": {serialize(data.points)}\n'

    file_content += "}\n"

    file_path.write_text(file_content)


def load_from_file(file_path: Union[Path, str]) -> Skin:
    if isinstance(file_path, str):
        file_path = Path(file_path)

    return Skin.from_dict(json.loads(file_path.read_text(encoding="utf-8")))


def closest_point_on_triangle(P: np.array, A: np.array, B: np.array, C: np.array):
    """Computes the closest point on a triangle defined by points A, B, and C to a point P."""
    # Compute edges
    ab = B - A
    ac = C - A
    ap = P - A

    # Compute dot products
    d1 = np.dot(ab, ap)
    d2 = np.dot(ac, ap)
    if d1 <= 0 and d2 <= 0:
        return A  # Closest to A

    # Check vertex region B
    bp = P - B
    d3 = np.dot(ab, bp)
    d4 = np.dot(ac, bp)
    if d3 >= 0 and d4 <= d3:
        return B  # Closest to B

    # Check edge AB
    vc = d1 * d4 - d3 * d2
    if vc <= 0 and d1 >= 0 and d3 <= 0:
        v = d1 / (d1 - d3)
        return A + v * ab

    # Check vertex region C
    cp = P - C
    d5 = np.dot(ab, cp)
    d6 = np.dot(ac, cp)
    if d6 >= 0 and d5 <= d6:
        return C  # Closest to C

    # Check edge AC
    vb = d5 * d2 - d1 * d6
    if vb <= 0 and d2 >= 0 and d6 <= 0:
        w = d2 / (d2 - d6)
        return A + w * ac

    # Check edge BC
    va = d3 * d6 - d5 * d4
    if va <= 0 and (d4 - d3) >= 0 and (d5 - d6) >= 0:
        w = (d4 - d3) / ((d4 - d3) + (d5 - d6))
        return B + w * (C - B)

    # Inside face region
    denom = np.dot(ab, ab) * np.dot(ac, ac) - np.dot(ab, ac) ** 2
    v = (np.dot(ap, ab) * np.dot(ac, ac) - np.dot(ap, ac) * np.dot(ab, ac)) / denom
    w = (np.dot(ap, ac) * np.dot(ab, ab) - np.dot(ap, ab) * np.dot(ab, ac)) / denom

    return A + ab * v + ac * w


def barycentric_coords(
    A: np.array, B: np.array, C: np.array, P: np.array
) -> tuple[float, float, float]:
    """Calculates the barycentric coordinates of point P with respect to triangle ABC."""
    v0 = B - A
    v1 = C - A
    v2 = P - A

    d00 = np.dot(v0, v0)
    d01 = np.dot(v0, v1)
    d11 = np.dot(v1, v1)
    d20 = np.dot(v2, v0)
    d21 = np.dot(v2, v1)

    denom = d00 * d11 - d01 * d01
    v = (d11 * d20 - d01 * d21) / denom
    w = (d00 * d21 - d01 * d20) / denom
    u = 1.0 - v - w

    return u, v, w


def closest_triangle_with_barycentric(P, triangle_points) -> tuple[int, tuple[float, float, float]]:
    """Finds the closest triangle to point P and returns its barycentric coordinates."""
    min_dist = float("inf")

    for i, (A, B, C) in enumerate(triangle_points):
        proj = closest_point_on_triangle(P, A, B, C)
        dist_sq = np.sum((proj - P) ** 2)
        if dist_sq < min_dist:
            min_dist = dist_sq
            closest_tri = i
            closest_proj = proj

    u, v, w = barycentric_coords(
        triangle_points[closest_tri][0],
        triangle_points[closest_tri][1],
        triangle_points[closest_tri][2],
        closest_proj,
    )

    return triangle_points[closest_tri], (u, v, w)


def get_weights_from_closest_points(skin: Skin, geom: str) -> list[float]:
    """Calculates the weights for the skin based on the closest points on the triangles."""
    print(type(skin))
    print(type(skin.points))
    print(len(skin.points))
    target_points = np.array(skin.points).reshape(-1, 3)
    target_triangles = np.array(skin.triangles).reshape(-1, 3)
    target_weights = np.array(skin.weights).reshape(-1, len(skin.influence_objects))

    sel_list: om2.MSelectionList = om2.MSelectionList()
    sel_list.add(geom)

    geom_path = sel_list.getDagPath(0)
    mfn_mesh: om2.MFnMesh = om2.MFnMesh(geom_path)

    points: list[float] = []
    P: om2.MPoint
    for P in mfn_mesh.getPoints():
        points += [P.x, P.y, P.z]
    points = np.array(points).reshape(-1, 3)
    weights: list[float] = []

    triangle_points = target_points[target_triangles]
    centroids = triangle_points.mean(axis=1)

    if len(target_triangles) > 8:
        max_candidates = 8
    else:
        max_candidates = len(target_triangles)

    for i, P in enumerate(points):

        distances = np.sum((centroids - P) ** 2, axis=1)

        candidate_ids = np.argpartition(distances, max_candidates)[:max_candidates]
        current_triangle_points = triangle_points[candidate_ids]

        (A, B, C), (u, v, w) = closest_triangle_with_barycentric(P, current_triangle_points)

        u_id = np.argmax((target_points == A).all(axis=1))
        v_id = np.argmax((target_points == B).all(axis=1))
        w_id = np.argmax((target_points == C).all(axis=1))

        u_weights, v_weights, w_weights = target_weights[[u_id, v_id, w_id]]

        current_weights = (u_weights * u) + (v_weights * v) + (w_weights * w)
        weights += list(current_weights)

        if i == 0:
            continue

        if not (i % 2000):
            print(f"Transferring {skin.name} to {geom} -- {i} of {len(points):,} done.")

    return weights

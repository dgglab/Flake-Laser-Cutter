import numpy as np

from gui_app import LayerState, align_dependents
from landmark_fit import Alignment


def _aligned(key, name, ref):
    return LayerState(key, name, is_image=True,
                      align=Alignment(ref, "similarity", [], [], np.eye(3), 0.0))


def test_align_dependents_lists_overlays_of_a_reference():
    layers = {
        "microscope_1": LayerState("microscope_1", "Microscope image 1", is_image=True),
        "image_1": _aligned("image_1", "Image 1", "image_2"),
        "image_2": LayerState("image_2", "Image 2", is_image=True),
        "image_3": _aligned("image_3", "Image 3", None),   # reference deleted
    }
    assert align_dependents(layers, "image_2") == ["Image 1"]
    assert align_dependents(layers, "microscope_1") == []
    assert align_dependents(layers, "image_1") == []

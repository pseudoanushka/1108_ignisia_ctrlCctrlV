"""C99 export for the project's numeric binary LightGBM model."""
import hashlib
import math
from pathlib import Path


def number(value):
    if not math.isfinite(value):
        raise ValueError("nonfinite tree or calibration parameter")
    return repr(float(value))


def export(booster, calibration, output: Path):
    digest = hashlib.sha256(booster.model_to_string().encode()).hexdigest()
    if calibration["model_sha256"] != digest:
        raise ValueError("calibrator and tree model do not match")
    model = booster.dump_model()
    if (model["objective"] != "binary sigmoid:1" or model["average_output"]
            or booster.num_feature() != 522 or model["num_tree_per_iteration"] != 1):
        raise ValueError("unsupported LightGBM configuration")
    nodes = []

    def visit(node):
        index = len(nodes)
        nodes.append(None)
        if "leaf_value" in node:
            if "leaf_coeff" in node:
                raise ValueError("linear leaf")
            nodes[index] = (number(node["leaf_value"]), 0, 0, -1, 0)
        else:
            if node["decision_type"] != "<=" or node["missing_type"] not in ("NaN", "None"):
                raise ValueError("unsupported split")
            threshold = node["threshold"]
            # For a feature without missing training values LightGBM maps NaN to 0.
            missing_left = (node["default_left"] if node["missing_type"] == "NaN"
                            else 0 <= threshold)
            nodes[index] = (number(threshold), visit(node["left_child"]),
                            visit(node["right_child"]), node["split_feature"], int(missing_left))
        return index

    roots = [visit(t["tree_structure"]) for t in model["tree_info"]]
    if not roots or len(nodes) >= 65536:
        raise ValueError("tree table size out of bounds")
    lines = [f"/* Offline only. LightGBM SHA-256 {digest} */"]
    for k in ("slope", "intercept", "epsilon"):
        lines.append(f"static const double cal_{k} = {number(calibration[k])};")
    lines += ["typedef struct { double value; uint16_t left, right; int16_t feature, missing_left; } Node;",
              "static const Node nodes[] = {"]
    lines.extend("    {" + ", ".join(map(str, row)) + "}," for row in nodes)
    lines += ["};", "static const uint16_t roots[] = {" + ", ".join(map(str, roots)) + "};",
              """static double tree_margin(const double *features) {
    double sum = 0;
    for (unsigned t = 0; t < sizeof roots / sizeof roots[0]; ++t) {
        const Node *n = nodes + roots[t];
        while (n->feature >= 0) {
            double x = features[n->feature];
            if (!isnan(x) && fabs(x) < 1e-10) x = 0;
            float rounded = (float)x;
            if (isinf(rounded)) return NAN;
            int left = isnan(rounded) ? n->missing_left : rounded <= n->value;
            n = nodes + (left ? n->left : n->right);
        }
        sum += n->value;
    }
    return sum;
}"""]
    output.write_text("\n".join(lines) + "\n", encoding="ascii")
    return {"trees": len(roots), "nodes": len(nodes)}

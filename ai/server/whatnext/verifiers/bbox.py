"""두 bbox 사이 관계를 계산하는 범용 geometry utility. 특정 object·장비·Step을 모른다.

box = (x0, y0, x1, y1) pixel.
"""


def width(b):
    return max(b[2] - b[0], 0.0)


def height(b):
    return max(b[3] - b[1], 0.0)


def area(b):
    return width(b) * height(b)


def center(b):
    return ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)


def intersection(a, b):
    x0, y0, x1, y1 = max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])
    return max(x1 - x0, 0.0) * max(y1 - y0, 0.0)


def iou(a, b):
    i = intersection(a, b)
    u = area(a) + area(b) - i
    return i / u if u > 0 else 0.0


def min_distance(a, b):
    """두 box 사이 최소 거리 (겹치면 0)."""
    dx = max(b[0] - a[2], a[0] - b[2], 0.0)
    dy = max(b[1] - a[3], a[1] - b[3], 0.0)
    return (dx * dx + dy * dy) ** 0.5


def expand(b, ex, ey):
    """box를 자기 폭의 ex배, 높이의 ey배만큼 양쪽으로 확장 (축별 비대칭 확장 가능)."""
    w, h = width(b), height(b)
    return (b[0] - ex * w, b[1] - ey * h, b[2] + ex * w, b[3] + ey * h)


def contains_point(b, p):
    return b[0] <= p[0] <= b[2] and b[1] <= p[1] <= b[3]


def relative_features(target, reference):
    """target box를 reference box 기준 좌표로 표현. 모든 값은 reference 폭 단위.

    dx/dy: 중심 차이, dtop/dbottom: target 윗변/아랫변 − reference 아랫변, dleft/dright: 좌우 변 차이,
    wr/hr: 크기 비. relation 설정이 이 중 어떤 feature를 쓸지 고른다.
    """
    rw = max(width(reference), 1e-6)
    tc, rc = center(target), center(reference)
    return {
        "dx": round((tc[0] - rc[0]) / rw, 4),
        "dy": round((tc[1] - rc[1]) / rw, 4),
        "dtop": round((target[1] - reference[3]) / rw, 4),
        "dbottom": round((target[3] - reference[3]) / rw, 4),
        "dleft": round((target[0] - reference[0]) / rw, 4),
        "dright": round((target[2] - reference[2]) / rw, 4),
        "wr": round(width(target) / rw, 4),
        "hr": round(height(target) / rw, 4),
    }


def keypoint_features(points, target, *, contact_idx=(), palm_idx=(), expand_x=0.0, expand_y=0.0):
    """actor keypoints와 target box의 관계. contact_idx: 접촉 판단에 쓸 keypoint index (예: 손가락 끝),
    palm_idx: 중심을 낼 keypoint index (예: 손목·손가락 뿌리). 거리는 target 대각선으로 정규화."""
    ex_t = expand(target, expand_x, expand_y)
    tw, th = width(target), height(target)
    n = max((tw * tw + th * th) ** 0.5, 1e-6)
    contact = [points[i] for i in contact_idx if i < len(points)]
    palm = [points[i] for i in palm_idx if i < len(points)]
    pc = (sum(p[0] for p in palm) / len(palm), sum(p[1] for p in palm) / len(palm)) if palm else None

    def dist(p):
        dx = max(target[0] - p[0], 0.0, p[0] - target[2])
        dy = max(target[1] - p[1], 0.0, p[1] - target[3])
        return (dx * dx + dy * dy) ** 0.5 / n

    return {
        "n_contact_points": len(contact),
        "n_contact_in_target": sum(contains_point(target, p) for p in contact),
        "n_contact_in_expanded_target": sum(contains_point(ex_t, p) for p in contact),
        "min_contact_distance_norm": round(min(dist(p) for p in contact), 4) if contact else None,
        "palm_center_in_expanded_target": contains_point(ex_t, pc) if pc else None,
        "palm_center_distance_norm": round(dist(pc), 4) if pc else None,
    }


def interaction_features(actor, target, *, expand_x=0.0, expand_y=0.0, norm=None):
    """actor(예: 손) box와 target box의 상호작용 feature. norm: 거리 정규화 길이 (기본 target 대각선)."""
    ta, aa = area(target), area(actor)
    inter = intersection(actor, target)
    tw, th = width(target), height(target)
    n = norm or max((tw * tw + th * th) ** 0.5, 1e-6)
    ac, tc = center(actor), center(target)
    ex_t = expand(target, expand_x, expand_y)
    return {
        "iou": round(iou(actor, target), 4),
        "inter_over_target": round(inter / ta, 4) if ta else 0.0,
        "inter_over_actor": round(inter / aa, 4) if aa else 0.0,
        "min_distance_norm": round(min_distance(actor, target) / n, 4),
        "center_distance_norm": round(((ac[0] - tc[0]) ** 2 + (ac[1] - tc[1]) ** 2) ** 0.5 / n, 4),
        # actor 중심의 target 기준 위치: 0~1이면 target 안 (x는 폭, y는 높이 단위)
        "actor_center_rel_x": round((ac[0] - target[0]) / tw, 4) if tw else None,
        "actor_center_rel_y": round((ac[1] - target[1]) / th, 4) if th else None,
        "actor_center_in_expanded_target": contains_point(ex_t, ac),
        "target_center_in_expanded_actor": contains_point(expand(actor, expand_x, expand_y), tc),
    }

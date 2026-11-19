// "여기" 상자 규칙 (learn.html locate()와 같은 규칙 — 서버 target_locate/1 값만 쓴다)
// - 정밀한 방법(sift_homography·sift_local·object_match)은 바로 그린다.
// - dino_patch는 두 번 연속 비슷한 자리일 때만 그린다.
// - 찾지 못하면(target_region=null) 이전 상자를 유지하되, 이전 상자가 없으면 그리지 않는다.

export const PRECISE = ["sift_homography", "sift_local", "object_match"];

const center = b => [b.x + b.width / 2, b.y + b.height / 2];
export function near(p, q, tol = 0.08) {
  if (!p || !q) return false;
  const [a, b] = center(p), [c, d] = center(q);
  return Math.abs(a - c) < tol && Math.abs(b - d) < tol;
}

/**
 * @param {object} r  target_locate/1 응답
 * @param {{overlay:object|null, lastBox:object|null, miss:number}} prev
 * @returns {{overlay:object|null, lastBox:object|null, miss:number, fresh:boolean}}
 */
export function nextOverlay(r, prev) {
  const b = (r && r.guidance && r.guidance.target_region) || null;
  const precise = PRECISE.includes(((r && r.match) || {}).method);
  const miss = b ? 0 : (prev.miss || 0) + 1;
  let overlay;
  if (b && (precise || near(b, prev.lastBox) || near(b, prev.overlay))) overlay = b;
  else overlay = b && prev.overlay ? prev.overlay : null;
  return { overlay, lastBox: b, miss, fresh: !!overlay && overlay !== prev.overlay };
}

/**
 * 정규화 상자(0~1, 원본 프레임 기준) → 화면 좌표 (카메라 미리보기는 cover로 채운다)
 * @returns {{left:number, top:number, width:number, height:number}}
 */
export function coverRect(box, frameW, frameH, viewW, viewH) {
  const s = Math.max(viewW / frameW, viewH / frameH);
  const ox = (viewW - frameW * s) / 2, oy = (viewH - frameH * s) / 2;
  return { left: ox + box.x * frameW * s, top: oy + box.y * frameH * s, width: box.width * frameW * s, height: box.height * frameH * s };
}

/** 추적: 상자를 찾은 순간 대비 전역 이동(px, 작은 회색 화면 기준)만큼 옮긴다 */
export function shiftedBox(box, sx, sy, w, h) {
  return { ...box, x: box.x + sx / w, y: box.y + sy / h };
}

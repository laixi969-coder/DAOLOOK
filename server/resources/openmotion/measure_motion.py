"""OpenMotion feature tracking, Apache-2.0. See the adjacent LICENSE.

Source: https://github.com/nexu-io/openmotion/blob/05fc0d6b9bac7f1cefec5e481d399dd0a47fc834/skills/openmotion-recreate/scripts/measure_motion.py
Daolook batches shot windows, retries short intervals after source tracking loss,
and exports compact observations. The tracking and suppression criteria are upstream.
"""
import json
import sys


def track_frames(frames, roi, max_width=640):
    import cv2
    import numpy as np

    x, y, width, height = roi
    size = (min(width, max_width), max(1, round(height * min(1, max_width / width))))
    scale = np.array([size[0] / width, size[1] / height])
    rows = []
    previous = points = origins = None
    initial_count = 0
    for time, image in frames:
        crop = image[y:y + height, x:x + width]
        if crop.shape[:2] != (height, width):
            return {'status': 'unresolved', 'reason': 'The region extends outside a decoded frame.', 'samples': rows}
        gray = cv2.cvtColor(cv2.resize(crop, size), cv2.COLOR_BGR2GRAY)
        if previous is None:
            points = cv2.goodFeaturesToTrack(gray, 160, .02, 6)
            if points is None or len(points) < 8:
                return {'status': 'unresolved', 'reason': 'Fewer than eight trackable features.', 'samples': []}
            origins = points.copy()
            initial_count = len(points)
        else:
            current, forward_ok, _ = cv2.calcOpticalFlowPyrLK(previous, gray, points, None)
            if current is None or forward_ok is None:
                return {'status': 'unresolved', 'reason': 'Forward tracking failed.', 'samples': rows}
            back, backward_ok, _ = cv2.calcOpticalFlowPyrLK(gray, previous, current, None)
            if back is None or backward_ok is None:
                return {'status': 'unresolved', 'reason': 'Backward tracking failed.', 'samples': rows}
            valid = (forward_ok.ravel() == 1) & (backward_ok.ravel() == 1)
            valid &= np.linalg.norm(back - points, axis=2).ravel() <= 1.25
            points, origins = current[valid], origins[valid]
            if len(points) < 8:
                return {'status': 'unresolved', 'reason': 'Fewer than eight features remain reliably tracked.', 'samples': rows}
        displacement = (points - origins).reshape(-1, 2) / scale
        median = np.median(displacement, axis=0)
        rows.append({'time': time, 'retainedFeatures': len(points),
                     'medianDxPx': float(median[0]), 'medianDyPx': float(median[1]),
                     'p25DisplacementPx': np.percentile(displacement, 25, axis=0).tolist(),
                     'p75DisplacementPx': np.percentile(displacement, 75, axis=0).tolist()})
        previous = gray
    if len(rows) < 2:
        return {'status': 'unresolved', 'reason': 'At least two decoded frames are needed.', 'samples': rows}
    positions = np.array([[row['medianDxPx'], row['medianDyPx']] for row in rows])
    indices = np.linspace(0, len(points) - 1, min(12, len(points))).astype(int)
    return {'status': 'measured', 'initialFeatures': initial_count, 'retainedFeatures': len(points),
            'spanPx': np.ptp(positions, axis=0).tolist(),
            'pathLengthPx': float(np.linalg.norm(np.diff(positions, axis=0), axis=1).sum()),
            'pointPairs': [{'start': (origins[index, 0] / scale + [x, y]).tolist(),
                           'end': (points[index, 0] / scale + [x, y]).tolist()} for index in indices],
            'samples': rows}


def measure_video(filename, start, end, roi, max_width):
    import cv2
    import numpy as np

    capture = cv2.VideoCapture(str(filename))
    width, height = int(capture.get(cv2.CAP_PROP_FRAME_WIDTH)), int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT))
    fps = capture.get(cv2.CAP_PROP_FPS)
    if not capture.isOpened() or min(width, height) <= 0 or not np.isfinite(fps) or fps <= 0:
        capture.release()
        return {'status': 'unresolved', 'reason': 'No decodable video with a usable frame rate.'}
    region = roi or [0, 0, width, height]
    capture.set(cv2.CAP_PROP_POS_FRAMES, round(start * fps))

    def frames():
        while True:
            ok, image = capture.read()
            if not ok:
                break
            time = capture.get(cv2.CAP_PROP_POS_MSEC) / 1000
            if time > end + .5 / fps:
                break
            yield time, image

    try:
        result = track_frames(frames(), region, max_width)
        rows = result.get('samples', [])
        if result['status'] == 'measured' and (rows[0]['time'] > start + 1 / fps or rows[-1]['time'] < end - 1 / fps):
            result.update(status='unresolved', reason='Decoded samples do not cover the requested interval.')
        return {**result, 'width': width, 'height': height, 'fps': fps, 'roi': region}
    finally:
        capture.release()


def suppression_warning(reference, output):
    import numpy as np

    if reference['status'] != 'measured' or output['status'] != 'measured':
        return None
    a = np.linalg.norm(np.array(reference['spanPx']) / [reference['width'], reference['height']])
    b = np.linalg.norm(np.array(output['spanPx']) / [output['width'], output['height']])
    return bool(a > .003 and b < a * .5)


def main():
    import cv2
    import math

    cv2.setNumThreads(1)
    results = []
    for window in json.load(sys.stdin):
        start, end = window['start'], window['end']
        try:
            observation = measure_video(sys.argv[1], start, end, None, 360)
            if 'reference' not in window and observation['status'] != 'measured' and end-start >= 1.2:
                # Cuts and occlusion can interrupt a track. Try fixed subintervals in order,
                # independent of the eventual motion amplitude. Never shorten only the output.
                middle = round((start+end)/2, 4)
                for left, right in ((start, middle), (middle, end)):
                    shorter = measure_video(sys.argv[1], left, right, None, 360)
                    if shorter['status'] == 'measured':
                        observation = shorter
                        start, end = left, right
                        break
        except cv2.error:
            observation = {'status': 'unresolved', 'reason': 'Decoding or feature tracking failed.'}
        keep = ('status', 'reason', 'width', 'height', 'fps', 'spanPx', 'initialFeatures', 'retainedFeatures')
        result = {k: observation[k] for k in keep if k in observation}
        result.update(start=start, end=end, frames=len(observation.get('samples', [])))
        if (start, end) != (window['start'], window['end']):
            result['requestedWindow'] = [window['start'], window['end']]
        if observation['status'] == 'measured':
            dx, dy = observation['spanPx']
            result['spanPercent'] = round(100 * math.hypot(dx / observation['width'], dy / observation['height']), 3)
        if 'reference' in window:
            result['possibleSuppressedMotion'] = suppression_warning(window['reference'], observation)
        results.append(result)
    json.dump(results, sys.stdout, allow_nan=False)


if __name__ == '__main__':
    main()

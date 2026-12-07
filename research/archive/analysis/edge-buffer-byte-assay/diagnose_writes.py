"""Bounded scalar-trace failure classifier; returns no HID or audio samples."""

HEADER = 'block,write_start_mono_ns,write_end_mono_ns,write_result,source_frame'


def diagnose(text, *, expected_size=334, source_frames=32 * 48000, max_rows=8192):
    result = {'schema': 1, 'status': 'unverified', 'stage': 'unknown'}
    if len(text) > 1_000_000 or not text.endswith('\n'):
        return result | {'stage': 'trace_length_or_incomplete'}
    lines = text.splitlines()
    if len(lines) < 3 or lines[0] != HEADER:
        return result | {'stage': 'header_missing'}
    footer = lines[-1]
    if not footer.startswith('# end,rows='):
        return result | {'stage': 'footer_missing', 'row_count': len(lines) - 1}
    fields = dict(part.split('=', 1) for part in footer[2:].strip().split(',') if '=' in part)
    if fields.get('truncated') != '0':
        return result | {'stage': 'trace_truncated', 'row_count': len(lines) - 2}
    if fields.get('clock_error') != '0':
        return result | {'stage': 'clock_error', 'row_count': len(lines) - 2}
    if fields.get('source_markers') != '1':
        return result | {'stage': 'source_marker_footer', 'row_count': len(lines) - 2}
    try:
        claimed = int(fields['rows'])
    except (KeyError, ValueError):
        return result | {'stage': 'footer_count_invalid'}
    count = len(lines) - 2
    if claimed != count or not 10 <= count <= max_rows:
        return result | {'stage': 'row_count_invalid', 'row_count': count, 'claimed_rows': claimed}
    previous_ticket, previous_end, previous_label = -1, 0, None
    labeled = unlabeled = 0
    for row_number, line in enumerate(lines[1:-1], 1):
        try:
            parts = line.split(',')
            if len(parts) != 5:
                raise ValueError
            ticket, begin, end, size, frame = map(int, parts)
        except ValueError:
            return result | {'stage': 'row_format', 'row': row_number}
        if ticket < 0 or ticket <= previous_ticket:
            return result | {'stage': 'ticket_order', 'row': row_number}
        if not 0 < begin <= end or begin < previous_end:
            return result | {'stage': 'write_clock_order', 'row': row_number}
        if size != expected_size:
            return result | {'stage': 'write_size', 'row': row_number}
        if not -1 <= frame <= source_frames - 512:
            return result | {'stage': 'source_range', 'row': row_number}
        if frame >= 0:
            labeled += 1
            if previous_label is not None:
                old_ticket, old_frame = previous_label
                if ticket != old_ticket + 1:
                    return result | {'stage': 'labeled_ticket_gap', 'row': row_number,
                                     'ticket_delta': ticket - old_ticket, 'labeled': labeled}
                delta = frame - old_frame
                if delta != 512:
                    return result | {'stage': 'labeled_source_step', 'row': row_number,
                                     'source_delta_frames': delta, 'labeled': labeled}
            previous_label = ticket, frame
        else:
            unlabeled += 1
        previous_ticket, previous_end = ticket, end
    if labeled < 10:
        return result | {'stage': 'too_few_labels', 'labeled': labeled, 'unlabeled': unlabeled}
    return result | {'stage': 'validator_disagreement', 'row_count': count,
                     'labeled': labeled, 'unlabeled': unlabeled}

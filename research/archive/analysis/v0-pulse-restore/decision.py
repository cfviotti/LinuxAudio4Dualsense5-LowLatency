"""Bounded, source-only route decision; no live PipeWire calls or side effects."""
EDGE='dualsense-edge-headphones'

def decide(selected, current, original_sink, returned_sink, fallback, observed_user_move):
    """Allow one move only for the exact observed stream and fallback.

    Inputs must come from a trusted, current graph observer. The comparison is
    sampled and does not make the subsequent Pulse move atomic.
    """
    if observed_user_move:
        return 'skip_user_move_observed'
    if not isinstance(selected,dict) or not isinstance(current,dict):
        return 'skip_missing_stream'
    for key in ('index','client','pid','serial'):
        if selected.get(key) is None or current.get(key) is None:
            return 'skip_incomplete_identity'
        if selected[key]!=current[key]:
            return 'skip_replaced_stream'
    if (fallback in (None, EDGE) or not isinstance(original_sink,int)
            or not isinstance(returned_sink,int) or original_sink==returned_sink):
        return 'skip_sink_unconfirmed'
    if selected.get('route')!=EDGE or current.get('route')!=fallback:
        return 'skip_route_changed'
    return 'move_once'

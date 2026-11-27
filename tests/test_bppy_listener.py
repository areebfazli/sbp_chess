from bppy import BEvent
from sbp_engine.strategy import TraceCaptureListener

def test_trace_capture_listener_initialization():
    listener = TraceCaptureListener()
    assert listener.captured_event is None

def test_trace_capture_listener_captures_first_event():
    listener = TraceCaptureListener()
    event1 = BEvent("e4", {"scenario": "Open with e4"})
    event2 = BEvent("d4", {"scenario": "Open with d4"})
    
    listener.event_selected(None, event1)
    assert listener.captured_event == event1
    assert listener.captured_event.name == "e4"
    assert listener.captured_event.data["scenario"] == "Open with e4"
    
    # Should not overwrite with second event
    listener.event_selected(None, event2)
    assert listener.captured_event == event1

def test_trace_capture_listener_handles_null_events():
    listener = TraceCaptureListener()
    
    # Selecting None should work and not crash
    listener.event_selected(None, None)
    assert listener.captured_event is None
    
    # Subsequent valid events should still be captured
    event1 = BEvent("e4")
    listener.event_selected(None, event1)
    assert listener.captured_event == event1

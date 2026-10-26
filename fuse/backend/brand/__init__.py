"""Brand pipeline — a separate lane from the brainrot / explainer pipeline.

Deliberately does not share routers, services or job state with the six-step
Studio flow. That flow is finished and working; brand videos have a different
input (client assets rather than a topic), a different output shape (any of
four aspect ratios rather than 9:16), and a different human-in-the-loop model
(review and revise a plan rather than step through a wizard). Bolting the two
together would make both worse.

What *is* shared is deliberate and narrow: `config` for paths and the ffmpeg
binary, and `services.caption_service` if brand videos end up wanting burned
captions.
"""

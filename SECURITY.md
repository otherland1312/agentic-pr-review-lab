# Security

**Report a problem** through GitHub's private vulnerability reporting: the "Security" tab of this repository, then
"Report a vulnerability". Please do not open a public issue for it.

**Versions.** Only the newest release and `main` get repairs.

**What this is built for.** A research lab that runs on one machine. The workflows run in a local n8n and write local
drafts. They post nothing to GitHub. The review agents run in containers without direct network access, and a proxy
outside the container holds the real token ([reviewer/sandbox.py](reviewer/sandbox.py)). It is not built to run as a
shared or public service.

**Security problems in other projects** that the lab finds while it reviews their code go to the owner of the lab, not
into this repository.

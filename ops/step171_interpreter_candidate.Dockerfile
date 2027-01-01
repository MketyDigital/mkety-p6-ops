# Consolidated candidate, no deployment.
FROM mketyprodacr.azurecr.io/studio-ltx-runtime@sha256:fd5ca5f14260ba67a754ca662e847c3b3dfef35254a2e64f02f254f649c6d557 AS repair
USER root
COPY step171_verify_launcher.py step169_temporary_installer.py installer-1.1.0-py3-none-any.whl step149_requests_repair.py step166_dependency_bundle.py requests-2.34.2-py3-none-any.whl charset_normalizer-3.5.3-py3-none-any.whl urllib3-2.8.1-py3-none-any.whl /tmp/p6-requests-repair/
RUN --network=none set -eu; \
    cd /tmp/p6-requests-repair; \
    python -B step166_dependency_bundle.py before .; \
    python -B step169_temporary_installer.py .; \
    python -B step166_dependency_bundle.py after .; \
    python -B step171_verify_launcher.py record /tmp/p6-repair-python.sha256; \
    rm -rf /tmp/p6-requests-repair
USER 10001:10001
FROM repair AS verify
COPY step171_verify_launcher.py step104_import_probe.py step144_marking_probe.py step171_repair_smoke.py /tmp/p6-repair-smoke/
RUN --network=none python -B /tmp/p6-repair-smoke/step171_verify_launcher.py launch /tmp/p6-repair-python.sha256 /tmp/p6-repair-smoke/step171_repair_smoke.py
# Final stage inherits only the repaired runtime; the verification files
# stay in the intermediate stage. Explicit COPY forces verified stage.
FROM repair AS candidate
COPY --from=verify /tmp/p6-repair-smoke/step171_repair_smoke.py /tmp/p6-repair-verified.py
# Do not change entrypoint, runtime model files or original network restrictions.
# Exact marking import, full dependency baseline and image-config comparison
# must pass separately before any GPU deployment.

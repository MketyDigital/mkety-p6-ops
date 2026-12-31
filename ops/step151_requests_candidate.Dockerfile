# Candidate only. No registry build or publication authorized by this file.
# Requires reviewed, hash-verified wheel in an explicitly assembled context.
FROM mketyprodacr.azurecr.io/studio-ltx-runtime@sha256:fd5ca5f14260ba67a754ca662e847c3b3dfef35254a2e64f02f254f649c6d557 AS repair
USER root
COPY step149_requests_repair.py step150_repair_inventory.py requests-2.34.2-py3-none-any.whl /tmp/p6-requests-repair/
RUN --network=none set -eu; \
    cd /tmp/p6-requests-repair; \
    python -B step149_requests_repair.py base requests-2.34.2-py3-none-any.whl; \
    python -B step150_repair_inventory.py before before.json; \
    printf '%s\n' 'requests==2.34.2 --hash=sha256:2a0d60c172f83ac6ab31e4554906c0f3b3588d37b5cb939b1c061f4907e278e0' > requirements.txt; \
    python -m pip --disable-pip-version-check install --no-index --no-deps --no-compile --require-hashes --find-links=/tmp/p6-requests-repair -r requirements.txt; \
    python -B step150_repair_inventory.py after before.json; \
    rm -rf /tmp/p6-requests-repair
USER 10001:10001
FROM repair AS verify
COPY step104_import_probe.py step144_marking_probe.py step151_repair_smoke.py /tmp/p6-repair-smoke/
RUN --network=none env -i PATH=/usr/local/bin:/usr/bin:/bin PYTHONPATH=/opt/ltx-core:/opt/ltx-pipelines HOME=/tmp CUDA_VISIBLE_DEVICES= HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 PYTHONDONTWRITEBYTECODE=1 TOKENIZERS_PARALLELISM=false OMP_NUM_THREADS=2 MKL_NUM_THREADS=2 python -B /tmp/p6-repair-smoke/step151_repair_smoke.py
# Final stage inherits only the repaired runtime; the verification files
# stay in the intermediate stage. Explicit COPY forces verified stage.
FROM repair AS candidate
COPY --from=verify /tmp/p6-repair-smoke/step151_repair_smoke.py /tmp/p6-repair-verified.py
# Do not change entrypoint, runtime model files or original network restrictions.
# Exact marking import, full dependency baseline and image-config comparison
# must pass separately before any GPU deployment.

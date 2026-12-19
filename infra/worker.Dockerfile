FROM public.ecr.aws/lambda/python:3.12
COPY backend/constraints.txt /tmp/build/constraints.txt
COPY backend/api/requirements.txt /tmp/build/api-requirements.txt
COPY backend/optimizer/requirements.txt /tmp/build/optimizer-requirements.txt
RUN pip install --no-cache-dir -c /tmp/build/constraints.txt -r /tmp/build/api-requirements.txt -r /tmp/build/optimizer-requirements.txt
COPY backend/api/*.py ${LAMBDA_TASK_ROOT}/backend/api/
COPY backend/optimizer/*.py ${LAMBDA_TASK_ROOT}/backend/optimizer/
COPY backend/verifier/*.py ${LAMBDA_TASK_ROOT}/backend/verifier/
COPY schemas/ ${LAMBDA_TASK_ROOT}/schemas/
CMD ["backend.api.worker.lambda_handler"]

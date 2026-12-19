FROM public.ecr.aws/lambda/python:3.12
COPY backend/constraints.txt backend/api/requirements.txt /tmp/build/
COPY backend/optimizer/requirements.txt /tmp/build/optimizer-requirements.txt
RUN pip install --no-cache-dir -c /tmp/build/constraints.txt -r /tmp/build/requirements.txt -r /tmp/build/optimizer-requirements.txt
COPY backend/optimizer/*.py ${LAMBDA_TASK_ROOT}/backend/optimizer/
COPY backend/api/*.py ${LAMBDA_TASK_ROOT}/backend/api/
COPY schemas/ ${LAMBDA_TASK_ROOT}/schemas/
CMD ["backend.api.handler.lambda_handler"]

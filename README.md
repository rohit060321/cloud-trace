# CloudTrace

**Can the evidence actually prove what the AI says?** CloudTrace rebuilds a small AWS incident from synthetic CloudTrail records and IAM snapshots. Python checks each proposed claim against the evidence independently of the model. Each result carries a verdict, a reason and the IDs used to reach it.

The sample starts with an administrator editing the Reader role. Mira then assumes Reader and the session reads an S3 object. One claim reverses the read and the edit while citing both real IDs. Another describes an event absent from the case. Run the demo to see why these receive different verdicts.

## Run locally in Windows PowerShell

Install Python 3.12 and open the extracted project folder in VS Code. Run from the directory containing this README. The offline demo uses six hand-written claims and needs no cloud account or API key.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe cloudtrace.py examples/case.json --claims examples/claims.json
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe evaluate.py
Get-Content reports/report.json
```

## macOS or Linux

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python cloudtrace.py examples/case.json --claims examples/claims.json
python -m pytest -q
python evaluate.py
```

Below, use the virtual environment's Python for each command. In PowerShell, replace `python` with `.\.venv\Scripts\python.exe` if the environment is inactive.

## Read the result

The JSON file defaults to `reports/report.json`. Choose a separate output with `--out reports/experiment.json`. The report includes the input digest, claim source, timeline, role chains, snapshot differences, known gaps and all proposed claims. Treat only SUPPORTED claims as established within the fixture's assumptions.

| Sample assertion | Expected | Why |
| --- | --- | --- |
| Mira assumed Reader for read | SUPPORTED | The temporary key and session ARN match issue |
| edit happened before read | SUPPORTED | The timestamps are three minutes apart |
| edit added an Allow covering the read | SUPPORTED | Two snapshots bracket the edit and the later session uses Reader |
| read names GetObject and the expected object | SUPPORTED | Both recorded fields match |
| read happened before edit | CONTRADICTED | The recorded order is reversed |
| missing names the same object | UNKNOWN | The referenced event is absent |

Open `examples/case.json` alongside the report. For the permission claim, follow read → issue → edit → before and after. Remove the before snapshot in a copy and rerun with that file. The permission verdict should change to UNKNOWN. Change the expected resource in a copy of the fourth claim to see a contradiction. Changing only citations never changes a verdict.

## How it works

1. **Ingest** — runtime/app/evidence.py validates timezone-aware timestamps and the case schema. It collapses duplicate IDs, rejects conflicting normalized records and sorts by event time. One case represents one selected incident window.
2. **Reconstruct** — reconstruct.py follows AssumeRole sessions by temporary key and session ARN. Named links show shared actors, resources, sessions and target roles. Snapshot pairs must bracket one observed successful PutRolePolicy on the same role.
3. **Propose** — run.py accepts replay JSON or requests structured claims through Amazon Bedrock Converse. Only the reduced investigation bundle goes to the model. Invalid output gets one repair attempt. No fallback silently replaces a failed model with the example.
4. **Verify** — verify.py reads reconstructed evidence independently. IDENTITY tests the immediate issuer. TEMPORAL tests whether event precedes the ID in before, with a one-second uncertainty band. PERMISSION_CHANGE checks an added Allow against the later S3 GetObject action and resource. REFERENCE compares an event name and resource. Missing evidence cannot independently prove a contradiction.
5. **Report** — cloudtrace.py writes local JSON. The Lambda entry point in handler.py reads an S3 upload and writes a report under a separate prefix.

## Supply your own synthetic case

Use the examples as the exact input contract. This is a normalized teaching format, not an arbitrary CloudTrail export. Use one account, pathless roles and one incident per file. Limit inputs to 1 MB, 500 records, 100 snapshots and 40 claims.

- Records require eventID, eventTime, eventSource, eventName and userIdentity.arn. Use resourceArn for the normalized S3 object ARN. An assumed-role call also needs userIdentity.accessKeyId. The issuing response needs credentials.accessKeyId and assumedRoleUser.arn under responseElements. Use invented identifiers only.
- Each snapshot needs a unique id, time, role ARN and the complete list of statements for the modeled inline policy. Use distinct timestamps and capture the after snapshot before the read. Assume no other unrecorded changes in that interval.
- The claims file contains a claims array. Every entry includes kind, event and citations. Inspect examples/claims.json for the additional fields. Snapshot and event IDs share a namespace.
- Simple Allow statements support strings or lists and * or ? wildcards. Conditions, Deny, NotAction and unsupported forms lead to uncertainty. The model checks an added statement only. It cannot establish effective authorization, intent, successful data transfer or causality.

## Live model mode

Use synthetic data only. Configure an AWS CLI profile and region with access to a regional Bedrock foundation model that supports Converse, system messages and on-demand invocation. Set MODEL_ID to its actual ID in your region. The adapter uses AWS credentials through boto3. It has no separate provider key. Live requests can cost money.

```powershell
aws sts get-caller-identity
$env:MODEL_ID = 'replace-with-your-regional-model-id'
python cloudtrace.py examples/case.json --model $env:MODEL_ID --out reports/live.json
```

Model output varies. A context over 32,000 serialized characters is refused. If access fails, check the profile, region, model availability and bedrock:InvokeModel. Cross-region inference profiles are outside the template's policy.

## Deploy the S3 → Lambda → S3 demo

Install AWS CLI, SAM CLI and Docker. Use a sandbox AWS profile with deployment permissions for CloudFormation, IAM, S3 and Lambda. Start Docker for the Linux-compatible build. Set a billing alert before deployment. The default stack runs offline replay in Lambda. For live generation add `--parameter-overrides "ModelId=$env:MODEL_ID"` to the deploy command. Supplying a model makes Lambda ignore uploaded claims.

```powershell
python package_case.py
sam validate --lint
sam build --use-container
sam deploy --stack-name cloud-trace --resolve-s3 --capabilities CAPABILITY_IAM
$bucket = aws cloudformation describe-stacks --stack-name cloud-trace --query "Stacks[0].Outputs[?OutputKey=='Bucket'].OutputValue" --output text
aws s3 cp reports/upload.json "s3://$bucket/input/demo.json"
aws s3 ls "s3://$bucket/reports/"
aws s3 sync "s3://$bucket/reports/" reports/cloud/
```

Allow time for asynchronous processing before listing and syncing. The uploader bundles case and claims into a single JSON object so the function cannot start with half a case. Use distinct input names. The handler checks the notification ETag, decodes the key and ignores objects outside input/*.json. Reports use a digest of the upload and model ID. Repeated uploads can invoke the model again and replace the same report. The case SHA in Lambda uses sorted, reserialized case JSON. Local mode hashes the original file bytes.

If no report appears, check `sam logs -n Investigator --stack-name cloud-trace --tail`, the upload prefix, file size and case format. A stale ETag can indicate an overwritten object. Use the lowercase stack name shown. The SAM template creates a private bucket and scopes function access to input reads, report writes and optionally the selected model.

**Cleanup** — first download any reports to keep. Remove only demo objects from the dedicated stack bucket, empty any remaining test files you own, then run `sam delete --stack-name cloud-trace`. Check CloudWatch logs and build artifacts separately. Never empty a shared bucket.

## Evaluation and tests

`python evaluate.py` compares the same six fixed claims against examples/labels.json. Accepting every claim and checking citation existence each accept six including two unsupported assertions. Verification accepts four with zero unsupported assertions in this fixture. These deliberately constructed examples demonstrate the failure mode. They do not measure general accuracy or LLM performance. For a research study, label independent scenarios before generating claims, repeat model runs and report coverage, abstention, false support, cost and latency.

The tests cover shuffled duplicates, session conflicts, missing evidence, a benign unchanged policy, misleading citations, invalid model output, time ties, input size and an S3 notification with a fake client. GitHub Actions repeats linting, pytest, replay, evaluation and template checks. Live AWS execution requires separate credentials.

## Publish the archive with commit history

The distribution includes history.bundle alongside the source. Install Git and GitHub CLI. From the extracted folder run the following after installing the Python dependencies.

```powershell
gh auth login
gh auth setup-git
python publish.py
```

The publisher checks the login is rohit060321, clones the committed main branch into a temporary folder, reruns tests and evaluation, creates **private** rohit060321/cloud-trace and verifies the pushed SHA. It stops if creation fails and never force pushes. Publish before editing the extracted files. Only committed history is sent. To work locally with history use `git clone history.bundle ../cloud-trace-dev` from the archive directory. If creation succeeded but push failed, use that clone, set origin to https://github.com/rohit060321/cloud-trace.git and push main after checking the destination is empty.

## Scope and references

This two-day prototype investigates supplied evidence. It does not detect attacks, access real IAM configurations, evaluate multi-account permissions or provide production forensic guarantees. Keep secrets, real logs and private reports out of Git.

- [AWS S3 notification records](https://docs.aws.amazon.com/AmazonS3/latest/userguide/notification-content-structure.html)
- [SAM S3 events](https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/sam-property-function-s3.html)
- [Bedrock Converse](https://docs.aws.amazon.com/bedrock/latest/APIReference/API_runtime_Converse.html)
- [GitHub CLI repository creation](https://cli.github.com/manual/gh_repo_create)

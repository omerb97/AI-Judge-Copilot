# AI Judge Copilot — Azure Deployment Guide

## Prerequisites

1. Azure CLI installed and logged in (`az login`)
2. An Azure subscription (personal subscription recommended — corporate subscriptions may have restrictive policies)
3. An Azure AI Foundry project with a deployed GPT-4o model

## Step 1: Create Resource Group

```bash
az group create --name aijudge-rg --location eastus2
```

## Step 2: Deploy Infrastructure

```bash
cd infra
az deployment group create \
  --resource-group aijudge-rg \
  --template-file main.bicep \
  --parameters parameters.json
```

This creates:
- Storage Account (Blob + Queue)
- Azure Speech Service (S0)
- App Service Plan (B1 Linux)
- 5 App Services (rules, api, stt, judge, chair)
- Static Web App (Free tier)

## Step 3: Configure AI Foundry Credentials

After deployment, set the Azure AI Foundry endpoint and key on the judge and chair services:

```bash
# Get these from your Azure AI Foundry project
AI_ENDPOINT="https://your-project.openai.azure.com/"
AI_KEY="your-key"
AI_MODEL="gpt-4o"  # or your deployed model name

az webapp config appsettings set --resource-group aijudge-rg --name aijudge-judge \
  --settings AZURE_AI_ENDPOINT=$AI_ENDPOINT AZURE_AI_KEY=$AI_KEY AZURE_AI_MODEL=$AI_MODEL

az webapp config appsettings set --resource-group aijudge-rg --name aijudge-chair \
  --settings AZURE_AI_ENDPOINT=$AI_ENDPOINT AZURE_AI_KEY=$AI_KEY AZURE_AI_MODEL=$AI_MODEL
```

## Step 4: Deploy Application Code

Each service needs to be deployed to its App Service. Use zip deploy:

```bash
# Deploy rules service
cd rules-service
zip -r ../rules-service.zip . -x "*.pyc" "__pycache__/*" ".env" "venv/*"
az webapp deploy --resource-group aijudge-rg --name aijudge-rules --src-path ../rules-service.zip --type zip

# Deploy API gateway (needs shared/ in the package)
cd ..
zip -r api-gateway-deploy.zip api-gateway/ shared/ -x "*.pyc" "__pycache__/*" ".env" "venv/*"
az webapp deploy --resource-group aijudge-rg --name aijudge-api --src-path api-gateway-deploy.zip --type zip

# Deploy speech-to-text service
zip -r stt-deploy.zip speech-to-text-service/ shared/ -x "*.pyc" "__pycache__/*" ".env" "venv/*"
az webapp deploy --resource-group aijudge-rg --name aijudge-stt --src-path stt-deploy.zip --type zip

# Deploy judge service
zip -r judge-deploy.zip judge-service/ shared/ -x "*.pyc" "__pycache__/*" ".env" "venv/*"
az webapp deploy --resource-group aijudge-rg --name aijudge-judge --src-path judge-deploy.zip --type zip

# Deploy chair judge service
zip -r chair-deploy.zip chair-judge-service/ shared/ -x "*.pyc" "__pycache__/*" ".env" "venv/*"
az webapp deploy --resource-group aijudge-rg --name aijudge-chair --src-path chair-deploy.zip --type zip
```

## Step 5: Deploy Frontend

```bash
cd frontend
npm run build

# Get the Static Web App deployment token
TOKEN=$(az staticwebapp secrets list --name aijudge-web --resource-group aijudge-rg --query "properties.apiKey" -o tsv)

# Install and use SWA CLI
npx @azure/static-web-apps-cli deploy dist --deployment-token $TOKEN
```

Or set `VITE_API_URL` to the API gateway URL before building:
```bash
VITE_API_URL=https://aijudge-api.azurewebsites.net npm run build
```

## Step 6: Verify

1. Check each service health:
   ```bash
   curl https://aijudge-rules.azurewebsites.net/health
   curl https://aijudge-api.azurewebsites.net/health
   curl https://aijudge-stt.azurewebsites.net/health
   curl https://aijudge-judge.azurewebsites.net/health
   curl https://aijudge-chair.azurewebsites.net/health
   ```

2. Check rules are loaded:
   ```bash
   curl https://aijudge-rules.azurewebsites.net/rules
   ```

3. Open the frontend URL and try uploading a test debate!

## Troubleshooting

- **Corporate subscription policy errors**: Use a personal Azure subscription. Corp subscriptions often require private endpoints, AAD-only auth, and VNet integration.
- **App Service startup failures**: Check logs with `az webapp log tail --resource-group aijudge-rg --name <service-name>`
- **Missing AI model**: Ensure you've deployed a model in Azure AI Foundry and the model name matches `AZURE_AI_MODEL`.

## Cost Estimate (approximate monthly)

| Resource | SKU | ~Cost/month |
|----------|-----|-------------|
| App Service Plan | B1 (5 apps) | ~$13 |
| Storage Account | Standard LRS | ~$1-5 |
| Speech Service | S0 (pay-per-use) | ~$1/hr of audio |
| Azure OpenAI | Pay-per-token | ~$0.01-0.10 per debate |
| Static Web App | Free | $0 |
| **Total** | | **~$15-20 + usage** |

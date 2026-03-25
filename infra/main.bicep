@description('Location for all resources')
param location string = resourceGroup().location

@description('Base name for resources (used as prefix)')
param baseName string = 'aijudge'

@description('Unique suffix to avoid naming collisions')
param uniqueSuffix string = uniqueString(resourceGroup().id)

// ─── Variables ───
var storageAccountName = '${baseName}${uniqueSuffix}'
var appServicePlanName = '${baseName}-plan'
var speechServiceName = '${baseName}-speech'
var rulesServiceName = '${baseName}-rules'
var apiGatewayName = '${baseName}-api'
var sttServiceName = '${baseName}-stt'
var judgeServiceName = '${baseName}-judge'
var chairServiceName = '${baseName}-chair'
var staticWebAppName = '${baseName}-web'

// ─── Storage Account (Blob + Queue) ───
// NOTE: Adjust network/auth settings based on your Azure subscription policies.
// Corporate subscriptions may require: allowSharedKeyAccess=false, private endpoints, VNet integration.
resource storageAccount 'Microsoft.Storage/storageAccounts@2023-05-01' = {
  name: storageAccountName
  location: location
  sku: {
    name: 'Standard_LRS'
  }
  kind: 'StorageV2'
  properties: {
    accessTier: 'Hot'
    supportsHttpsTrafficOnly: true
    minimumTlsVersion: 'TLS1_2'
    allowSharedKeyAccess: true  // Set to false if org policy requires AAD-only auth
    networkAcls: {
      defaultAction: 'Allow'    // Set to 'Deny' + add VNet rules if org policy requires
    }
  }
}

resource blobService 'Microsoft.Storage/storageAccounts/blobServices@2023-05-01' = {
  parent: storageAccount
  name: 'default'
}

resource debatesContainer 'Microsoft.Storage/storageAccounts/blobServices/containers@2023-05-01' = {
  parent: blobService
  name: 'debates'
  properties: {
    publicAccess: 'None'
  }
}

resource rulesContainer 'Microsoft.Storage/storageAccounts/blobServices/containers@2023-05-01' = {
  parent: blobService
  name: 'rules'
  properties: {
    publicAccess: 'None'
  }
}

resource queueService 'Microsoft.Storage/storageAccounts/queueServices@2023-05-01' = {
  parent: storageAccount
  name: 'default'
}

resource transcriptionQueue 'Microsoft.Storage/storageAccounts/queueServices/queues@2023-05-01' = {
  parent: queueService
  name: 'transcription-queue'
}

resource judgingQueue 'Microsoft.Storage/storageAccounts/queueServices/queues@2023-05-01' = {
  parent: queueService
  name: 'judging-queue'
}

resource chairQueue 'Microsoft.Storage/storageAccounts/queueServices/queues@2023-05-01' = {
  parent: queueService
  name: 'chair-queue'
}

// ─── Speech Service ───
resource speechService 'Microsoft.CognitiveServices/accounts@2024-04-01-preview' = {
  name: speechServiceName
  location: location
  sku: {
    name: 'S0'
  }
  kind: 'SpeechServices'
  properties: {
    customSubDomainName: speechServiceName
    publicNetworkAccess: 'Enabled'
  }
}

// ─── App Service Plan (shared by all backend services) ───
resource appServicePlan 'Microsoft.Web/serverfarms@2023-12-01' = {
  name: appServicePlanName
  location: location
  sku: {
    name: 'S1'
    tier: 'Standard'
    capacity: 1
  }
  kind: 'linux'
  properties: {
    reserved: true
  }
}

// ─── Rules Service ───
resource rulesService 'Microsoft.Web/sites@2023-12-01' = {
  name: rulesServiceName
  location: location
  kind: 'app,linux'
  properties: {
    serverFarmId: appServicePlan.id
    siteConfig: {
      linuxFxVersion: 'PYTHON|3.11'
      appCommandLine: 'uvicorn app.main:app --host 0.0.0.0 --port 8000'
      appSettings: [
        { name: 'USE_LOCAL_RULES', value: 'true' }
        { name: 'AZURE_STORAGE_CONNECTION_STRING', value: storageAccount.listKeys().keys[0].value }
        { name: 'SCM_DO_BUILD_DURING_DEPLOYMENT', value: 'true' }
      ]
    }
    httpsOnly: true
  }
}

// ─── API Gateway ───
resource apiGateway 'Microsoft.Web/sites@2023-12-01' = {
  name: apiGatewayName
  location: location
  kind: 'app,linux'
  properties: {
    serverFarmId: appServicePlan.id
    siteConfig: {
      linuxFxVersion: 'PYTHON|3.11'
      appCommandLine: 'uvicorn app.main:app --host 0.0.0.0 --port 8000'
      appSettings: [
        { name: 'AZURE_STORAGE_CONNECTION_STRING', value: 'DefaultEndpointsProtocol=https;AccountName=${storageAccount.name};AccountKey=${storageAccount.listKeys().keys[0].value};EndpointSuffix=core.windows.net' }
        { name: 'RULES_SERVICE_URL', value: 'https://${rulesServiceName}.azurewebsites.net' }
        { name: 'SCM_DO_BUILD_DURING_DEPLOYMENT', value: 'true' }
      ]
    }
    httpsOnly: true
  }
}

// ─── Speech-to-Text Service ───
resource sttService 'Microsoft.Web/sites@2023-12-01' = {
  name: sttServiceName
  location: location
  kind: 'app,linux'
  properties: {
    serverFarmId: appServicePlan.id
    siteConfig: {
      linuxFxVersion: 'PYTHON|3.11'
      appCommandLine: 'uvicorn app.main:app --host 0.0.0.0 --port 8000'
      appSettings: [
        { name: 'AZURE_STORAGE_CONNECTION_STRING', value: 'DefaultEndpointsProtocol=https;AccountName=${storageAccount.name};AccountKey=${storageAccount.listKeys().keys[0].value};EndpointSuffix=core.windows.net' }
        { name: 'AZURE_SPEECH_KEY', value: speechService.listKeys().key1 }
        { name: 'AZURE_SPEECH_REGION', value: location }
        { name: 'SCM_DO_BUILD_DURING_DEPLOYMENT', value: 'true' }
      ]
    }
    httpsOnly: true
  }
}

// ─── Judge Service ───
resource judgeService 'Microsoft.Web/sites@2023-12-01' = {
  name: judgeServiceName
  location: location
  kind: 'app,linux'
  properties: {
    serverFarmId: appServicePlan.id
    siteConfig: {
      linuxFxVersion: 'PYTHON|3.11'
      appCommandLine: 'uvicorn app.main:app --host 0.0.0.0 --port 8000'
      appSettings: [
        { name: 'AZURE_STORAGE_CONNECTION_STRING', value: 'DefaultEndpointsProtocol=https;AccountName=${storageAccount.name};AccountKey=${storageAccount.listKeys().keys[0].value};EndpointSuffix=core.windows.net' }
        { name: 'RULES_SERVICE_URL', value: 'https://${rulesServiceName}.azurewebsites.net' }
        { name: 'AZURE_AI_ENDPOINT', value: '' }
        { name: 'AZURE_AI_KEY', value: '' }
        { name: 'AZURE_AI_MODEL', value: 'gpt-4o' }
        { name: 'SCM_DO_BUILD_DURING_DEPLOYMENT', value: 'true' }
      ]
    }
    httpsOnly: true
  }
}

// ─── Chair Judge Service ───
resource chairService 'Microsoft.Web/sites@2023-12-01' = {
  name: chairServiceName
  location: location
  kind: 'app,linux'
  properties: {
    serverFarmId: appServicePlan.id
    siteConfig: {
      linuxFxVersion: 'PYTHON|3.11'
      appCommandLine: 'uvicorn app.main:app --host 0.0.0.0 --port 8000'
      appSettings: [
        { name: 'AZURE_STORAGE_CONNECTION_STRING', value: 'DefaultEndpointsProtocol=https;AccountName=${storageAccount.name};AccountKey=${storageAccount.listKeys().keys[0].value};EndpointSuffix=core.windows.net' }
        { name: 'RULES_SERVICE_URL', value: 'https://${rulesServiceName}.azurewebsites.net' }
        { name: 'AZURE_AI_ENDPOINT', value: '' }
        { name: 'AZURE_AI_KEY', value: '' }
        { name: 'AZURE_AI_MODEL', value: 'gpt-4o' }
        { name: 'SCM_DO_BUILD_DURING_DEPLOYMENT', value: 'true' }
      ]
    }
    httpsOnly: true
  }
}

// ─── Static Web App (Frontend) ───
resource staticWebApp 'Microsoft.Web/staticSites@2023-12-01' = {
  name: staticWebAppName
  location: location
  sku: {
    name: 'Free'
    tier: 'Free'
  }
  properties: {
    buildProperties: {
      appLocation: '/frontend'
      outputLocation: 'dist'
    }
  }
}

// ─── Outputs ───
output storageAccountName string = storageAccount.name
output storageConnectionString string = 'DefaultEndpointsProtocol=https;AccountName=${storageAccount.name};AccountKey=${storageAccount.listKeys().keys[0].value};EndpointSuffix=core.windows.net'
output speechServiceKey string = speechService.listKeys().key1
output speechServiceRegion string = location
output rulesServiceUrl string = 'https://${rulesServiceName}.azurewebsites.net'
output apiGatewayUrl string = 'https://${apiGatewayName}.azurewebsites.net'
output sttServiceUrl string = 'https://${sttServiceName}.azurewebsites.net'
output judgeServiceUrl string = 'https://${judgeServiceName}.azurewebsites.net'
output chairServiceUrl string = 'https://${chairServiceName}.azurewebsites.net'
output staticWebAppUrl string = staticWebApp.properties.defaultHostname

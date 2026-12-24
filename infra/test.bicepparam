// Keys come from the settings of whoever runs this, never from a file in git.
using './main.bicep'

param stage = 'test'
param image = readEnvironmentVariable('SAM_IMAGE')
param registryUser = readEnvironmentVariable('REGISTRY_USER')
param registryToken = readEnvironmentVariable('REGISTRY_TOKEN')
param telegramToken = readEnvironmentVariable('TEST_TELEGRAM_BOT_TOKEN')
param webhookSecret = readEnvironmentVariable('TEST_WEBHOOK_SECRET')
param ltaKey = readEnvironmentVariable('LTA_ACCOUNT_KEY')
param googleKey = readEnvironmentVariable('GOOGLE_API_KEY')
param langsmithKey = readEnvironmentVariable('LANGSMITH_API_KEY')

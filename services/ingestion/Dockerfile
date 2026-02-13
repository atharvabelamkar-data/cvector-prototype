# Multi-stage build for TypeScript service
FROM node:20-slim AS builder

WORKDIR /app

# Install dependencies
COPY package*.json ./
RUN npm install

# Copy source and build
COPY tsconfig.json ./
COPY src ./src
RUN npm run build

# Production image
FROM node:20-slim

WORKDIR /app

# Copy package files and install production dependencies only
COPY package*.json ./
RUN npm install --only=production

# Copy compiled code from builder
COPY --from=builder /app/dist ./dist

# Run the service
CMD ["node", "dist/index.js"]

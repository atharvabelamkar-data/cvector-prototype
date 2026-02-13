# Multi-stage build for TypeScript
FROM node:20-slim AS builder

WORKDIR /app

# Install dependencies
COPY package.json ./
RUN npm install

# Copy source and build
COPY tsconfig.json ./
COPY src ./src
RUN npm run build

# Production stage
FROM node:20-slim

WORKDIR /app

# Copy package files and install production dependencies only
COPY package.json ./
RUN npm install --production

# Copy built application from builder
COPY --from=builder /app/dist ./dist

# Run the application
CMD ["node", "dist/index.js"]

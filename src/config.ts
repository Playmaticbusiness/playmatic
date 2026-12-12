import dotenv from 'dotenv';
import path from 'path';

// Cargar variables de entorno desde el archivo .env en la raíz del proyecto
dotenv.config({ path: path.resolve(process.cwd(), '.env') });

interface AppConfig {
    PORT: number;
    META_VERIFY_TOKEN: string;
    META_APP_SECRET: string;
    META_PAGE_ACCESS_TOKEN: string;
    META_GRAPH_API_VERSION: string;
    ALLOW_UNSIGNED_WEBHOOKS: boolean;
}

const requiredEnvVars = [
    'META_VERIFY_TOKEN',
    'META_APP_SECRET',
    'META_PAGE_ACCESS_TOKEN'
] as const;

const missingEnvVars = requiredEnvVars.filter((envVar) => !process.env[envVar]?.trim());

if (missingEnvVars.length > 0) {
    throw new Error(
        `[Config Error] Faltan variables de entorno obligatorias: ${missingEnvVars.join(', ')}. Configúralas en .env antes de iniciar el servidor.`
    );
}

export const config: AppConfig = {
    PORT: parseInt(process.env.PORT || '3000', 10),
    META_VERIFY_TOKEN: process.env.META_VERIFY_TOKEN as string,
    META_APP_SECRET: process.env.META_APP_SECRET as string,
    META_PAGE_ACCESS_TOKEN: process.env.META_PAGE_ACCESS_TOKEN as string,
    META_GRAPH_API_VERSION: 'v20.0',
    ALLOW_UNSIGNED_WEBHOOKS: process.env.ALLOW_UNSIGNED_WEBHOOKS === 'true'
};

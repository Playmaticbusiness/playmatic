import { Request, Response, NextFunction } from 'express';
import crypto from 'crypto';
import { config } from '../config';

// Extender la interfaz Request de Express para incluir el rawBody buffer
declare global {
    namespace Express {
        interface Request {
            rawBody?: Buffer;
        }
    }
}

/**
 * Middleware de seguridad para validar criptográficamente la firma X-Hub-Signature-256
 * enviada por los servidores de Meta en peticiones POST de Webhook.
 */
export function verifyMetaSignature(req: Request, res: Response, next: NextFunction): void {
    const rawHeader = req.headers['x-hub-signature-256'] ?? req.headers['x-hub-signature'];

    if (rawHeader === undefined) {
        if (config.ALLOW_UNSIGNED_WEBHOOKS) {
            console.warn('⚠️ [Seguridad Webhook] Petición sin cabecera de firma permitida por ALLOW_UNSIGNED_WEBHOOKS=true (solo desarrollo/pruebas).');
            return next();
        }
        console.warn('[Seguridad Webhook] Petición rechazada: falta la cabecera X-Hub-Signature.');
        res.status(403).json({ error: 'Forbidden: Missing signature header' });
        return;
    }

    if (typeof rawHeader !== 'string' || rawHeader.trim() === '') {
        console.warn('[Seguridad Webhook] Petición rechazada: formato de cabecera de firma inválido.');
        res.status(403).json({ error: 'Forbidden: Invalid signature format' });
        return;
    }

    if (!req.rawBody) {
        console.error('[Seguridad Webhook] Error interno: No se ha podido capturar el rawBody de la petición.');
        res.status(500).json({ error: 'Internal Server Error: Raw body not available' });
        return;
    }

    const parts = rawHeader.split('=');
    if (parts.length !== 2) {
        console.warn('[Seguridad Webhook] Petición rechazada: formato de firma inválido.');
        res.status(403).json({ error: 'Forbidden: Invalid signature format' });
        return;
    }

    const [algorithm, providedSignatureHex] = parts;
    if (
        (algorithm !== 'sha256' && algorithm !== 'sha1') ||
        !providedSignatureHex ||
        providedSignatureHex.length % 2 !== 0 ||
        !/^[0-9a-fA-F]+$/.test(providedSignatureHex)
    ) {
        console.warn('[Seguridad Webhook] Petición rechazada: algoritmo o firma hexadecimal inválidos.');
        res.status(403).json({ error: 'Forbidden: Invalid signature format' });
        return;
    }

    try {
        const expectedSignatureHex = crypto
            .createHmac(algorithm, config.META_APP_SECRET)
            .update(req.rawBody)
            .digest('hex');

        const providedBuffer = Buffer.from(providedSignatureHex, 'hex');
        const expectedBuffer = Buffer.from(expectedSignatureHex, 'hex');

        if (
            providedBuffer.length !== expectedBuffer.length ||
            !crypto.timingSafeEqual(providedBuffer, expectedBuffer)
        ) {
            console.warn('[Seguridad Webhook] Petición rechazada: firma HMAC no coincide.');
            res.status(403).json({ error: 'Forbidden: Invalid signature' });
            return;
        }

        // Firma válida y verificada
        console.log('[Seguridad Webhook] Firma válida.');
        next();
    } catch {
        console.warn('[Seguridad Webhook] Petición rechazada: excepción durante la validación de la firma.');
        res.status(403).json({ error: 'Forbidden: Signature verification failed' });
    }
}

/**
 * Brand Customization Routes for InfographAI API
 */

import { Router, Request, Response } from 'express';
import { getBrandService, BrandProfile } from '../services/brand.js';
import type { BrandCustomization, ApiResponse } from '../types.js';

const router = Router();

/**
 * POST /api/brands
 * Create a new brand profile
 */
router.post('/', async (req: Request, res: Response) => {
  try {
    const { name, ...customization } = req.body as BrandCustomization & { name: string };

    if (!name || typeof name !== 'string') {
      const response: ApiResponse = {
        success: false,
        error: {
          code: 'INVALID_REQUEST',
          message: 'name is required',
        },
      };
      res.status(400).json(response);
      return;
    }

    const brandService = getBrandService();

    // Validate customization
    const validation = brandService.validateCustomization(customization);
    if (!validation.valid) {
      const response: ApiResponse = {
        success: false,
        error: {
          code: 'INVALID_BRAND',
          message: 'Invalid brand customization',
          details: validation.errors,
        },
      };
      res.status(400).json(response);
      return;
    }

    const profile = await brandService.createProfile(name, customization);

    const response: ApiResponse<BrandProfile> = {
      success: true,
      data: profile,
    };
    res.status(201).json(response);
  } catch (error) {
    const response: ApiResponse = {
      success: false,
      error: {
        code: 'CREATE_ERROR',
        message: error instanceof Error ? error.message : 'Unknown error',
      },
    };
    res.status(500).json(response);
  }
});

/**
 * GET /api/brands
 * List all brand profiles
 */
router.get('/', async (_req: Request, res: Response) => {
  try {
    const brandService = getBrandService();
    const profiles = await brandService.listProfiles();

    const response: ApiResponse<BrandProfile[]> = {
      success: true,
      data: profiles,
    };
    res.json(response);
  } catch (error) {
    const response: ApiResponse = {
      success: false,
      error: {
        code: 'LIST_ERROR',
        message: error instanceof Error ? error.message : 'Unknown error',
      },
    };
    res.status(500).json(response);
  }
});

/**
 * GET /api/brands/:id
 * Get a brand profile by ID
 */
router.get('/:id', async (req: Request, res: Response) => {
  try {
    const id = req.params.id as string;
    const brandService = getBrandService();
    const profile = await brandService.getProfile(id);

    if (!profile) {
      const response: ApiResponse = {
        success: false,
        error: {
          code: 'NOT_FOUND',
          message: `Brand profile ${id} not found`,
        },
      };
      res.status(404).json(response);
      return;
    }

    const response: ApiResponse<BrandProfile> = {
      success: true,
      data: profile,
    };
    res.json(response);
  } catch (error) {
    const response: ApiResponse = {
      success: false,
      error: {
        code: 'GET_ERROR',
        message: error instanceof Error ? error.message : 'Unknown error',
      },
    };
    res.status(500).json(response);
  }
});

/**
 * PUT /api/brands/:id
 * Update a brand profile
 */
router.put('/:id', async (req: Request, res: Response) => {
  try {
    const id = req.params.id as string;
    const updates = req.body as Partial<BrandCustomization>;

    const brandService = getBrandService();

    // Validate updates
    const validation = brandService.validateCustomization(updates);
    if (!validation.valid) {
      const response: ApiResponse = {
        success: false,
        error: {
          code: 'INVALID_BRAND',
          message: 'Invalid brand customization',
          details: validation.errors,
        },
      };
      res.status(400).json(response);
      return;
    }

    const profile = await brandService.updateProfile(id, updates);

    if (!profile) {
      const response: ApiResponse = {
        success: false,
        error: {
          code: 'NOT_FOUND',
          message: `Brand profile ${id} not found`,
        },
      };
      res.status(404).json(response);
      return;
    }

    const response: ApiResponse<BrandProfile> = {
      success: true,
      data: profile,
    };
    res.json(response);
  } catch (error) {
    const response: ApiResponse = {
      success: false,
      error: {
        code: 'UPDATE_ERROR',
        message: error instanceof Error ? error.message : 'Unknown error',
      },
    };
    res.status(500).json(response);
  }
});

/**
 * DELETE /api/brands/:id
 * Delete a brand profile
 */
router.delete('/:id', async (req: Request, res: Response) => {
  try {
    const id = req.params.id as string;
    const brandService = getBrandService();
    const deleted = await brandService.deleteProfile(id);

    if (!deleted) {
      const response: ApiResponse = {
        success: false,
        error: {
          code: 'NOT_FOUND',
          message: `Brand profile ${id} not found`,
        },
      };
      res.status(404).json(response);
      return;
    }

    const response: ApiResponse<{ deleted: boolean }> = {
      success: true,
      data: { deleted: true },
    };
    res.json(response);
  } catch (error) {
    const response: ApiResponse = {
      success: false,
      error: {
        code: 'DELETE_ERROR',
        message: error instanceof Error ? error.message : 'Unknown error',
      },
    };
    res.status(500).json(response);
  }
});

export default router;

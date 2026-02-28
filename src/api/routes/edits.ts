/**
 * Edit Tracking Routes for InfographAI API
 */

import { Router, Request, Response } from 'express';
import { getEditTracker } from '../services/edit-tracker.js';
import type { EditTrackingEntry, ApiResponse } from '../types.js';

const router = Router();

/**
 * POST /api/edits/:jobId
 * Record an edit for a presentation
 */
router.post('/:jobId', async (req: Request, res: Response) => {
  try {
    const jobId = req.params.jobId as string;
    const editData = req.body as Omit<EditTrackingEntry, 'id' | 'jobId' | 'timestamp'>;

    // Validate required fields
    if (
      editData.editType === undefined ||
      editData.slideIndex === undefined ||
      editData.previousValue === undefined ||
      editData.newValue === undefined
    ) {
      const response: ApiResponse = {
        success: false,
        error: {
          code: 'INVALID_REQUEST',
          message: 'editType, slideIndex, previousValue, and newValue are required',
        },
      };
      res.status(400).json(response);
      return;
    }

    // Validate editType
    const validEditTypes = ['text', 'layout', 'style', 'element', 'delete', 'add'];
    if (!validEditTypes.includes(editData.editType)) {
      const response: ApiResponse = {
        success: false,
        error: {
          code: 'INVALID_EDIT_TYPE',
          message: `editType must be one of: ${validEditTypes.join(', ')}`,
        },
      };
      res.status(400).json(response);
      return;
    }

    const tracker = getEditTracker();
    const entry = await tracker.recordEdit(jobId, editData);

    const response: ApiResponse<EditTrackingEntry> = {
      success: true,
      data: entry,
    };
    res.status(201).json(response);
  } catch (error) {
    const response: ApiResponse = {
      success: false,
      error: {
        code: 'RECORD_ERROR',
        message: error instanceof Error ? error.message : 'Unknown error',
      },
    };
    res.status(500).json(response);
  }
});

/**
 * GET /api/edits/:jobId
 * Get all edits for a presentation
 */
router.get('/:jobId', async (req: Request, res: Response) => {
  try {
    const jobId = req.params.jobId as string;
    const { slideIndex, editType, limit, offset } = req.query;

    const tracker = getEditTracker();
    const edits = await tracker.getEdits(jobId, {
      slideIndex: slideIndex ? parseInt(slideIndex as string, 10) : undefined,
      editType: editType as EditTrackingEntry['editType'] | undefined,
      limit: limit ? parseInt(limit as string, 10) : undefined,
      offset: offset ? parseInt(offset as string, 10) : undefined,
    });

    const response: ApiResponse<EditTrackingEntry[]> = {
      success: true,
      data: edits,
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
 * GET /api/edits/:jobId/summary
 * Get edit summary for a presentation
 */
router.get('/:jobId/summary', async (req: Request, res: Response) => {
  try {
    const jobId = req.params.jobId as string;

    const tracker = getEditTracker();
    const summary = await tracker.getEditSummary(jobId);

    const response: ApiResponse<typeof summary> = {
      success: true,
      data: summary,
    };
    res.json(response);
  } catch (error) {
    const response: ApiResponse = {
      success: false,
      error: {
        code: 'SUMMARY_ERROR',
        message: error instanceof Error ? error.message : 'Unknown error',
      },
    };
    res.status(500).json(response);
  }
});

/**
 * POST /api/edits/:jobId/undo
 * Undo the last edit
 */
router.post('/:jobId/undo', async (req: Request, res: Response) => {
  try {
    const jobId = req.params.jobId as string;

    const tracker = getEditTracker();
    const undoneEdit = await tracker.undoLastEdit(jobId);

    if (!undoneEdit) {
      const response: ApiResponse = {
        success: false,
        error: {
          code: 'NO_EDITS',
          message: 'No edits to undo',
        },
      };
      res.status(400).json(response);
      return;
    }

    const response: ApiResponse<EditTrackingEntry> = {
      success: true,
      data: undoneEdit,
    };
    res.json(response);
  } catch (error) {
    const response: ApiResponse = {
      success: false,
      error: {
        code: 'UNDO_ERROR',
        message: error instanceof Error ? error.message : 'Unknown error',
      },
    };
    res.status(500).json(response);
  }
});

/**
 * DELETE /api/edits/:jobId
 * Clear all edits for a presentation
 */
router.delete('/:jobId', async (req: Request, res: Response) => {
  try {
    const jobId = req.params.jobId as string;

    const tracker = getEditTracker();
    const count = await tracker.clearEdits(jobId);

    const response: ApiResponse<{ cleared: number }> = {
      success: true,
      data: { cleared: count },
    };
    res.json(response);
  } catch (error) {
    const response: ApiResponse = {
      success: false,
      error: {
        code: 'CLEAR_ERROR',
        message: error instanceof Error ? error.message : 'Unknown error',
      },
    };
    res.status(500).json(response);
  }
});

/**
 * GET /api/edits/stats
 * Get global edit statistics
 */
router.get('/stats', async (_req: Request, res: Response) => {
  try {
    const tracker = getEditTracker();
    const stats = tracker.getStats();

    const response: ApiResponse<typeof stats> = {
      success: true,
      data: stats,
    };
    res.json(response);
  } catch (error) {
    const response: ApiResponse = {
      success: false,
      error: {
        code: 'STATS_ERROR',
        message: error instanceof Error ? error.message : 'Unknown error',
      },
    };
    res.status(500).json(response);
  }
});

export default router;

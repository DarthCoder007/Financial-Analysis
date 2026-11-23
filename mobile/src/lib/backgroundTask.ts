import { defineBackgroundTask } from './notifications';

// A module of its own: imports run in order, so index.ts defines the task before the router loads.
defineBackgroundTask();

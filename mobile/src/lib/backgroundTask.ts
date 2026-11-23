import { defineBackgroundTask } from './notifications';

// A module of its own, so that index.ts can define the task before the router loads and catch a failure.
defineBackgroundTask();

// `require` instead of `import` below: imports are hoisted, so a failing module could not be caught.
import { AppRegistry } from 'react-native';

import { CrashGuard } from './src/components/CrashGuard';
import { installGlobalHandler, reportCrash } from './src/lib/crash';

installGlobalHandler();
AppRegistry.setWrapperComponentProvider(() => CrashGuard);

// Before the router: Android starts this file without any screen when it runs the background task.
try {
  require('./src/lib/backgroundTask');
} catch (error) {
  console.warn('Background checks unavailable', error); // alerts still arrive while the app is open
}

try {
  require('expo-router/entry');
} catch (error) {
  reportCrash(error);
  AppRegistry.registerComponent('main', () => () => null); // the wrapper shows the error in its place
}

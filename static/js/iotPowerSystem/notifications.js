/**
 * DEPRECATED: This file has been replaced by notifications-polling.js
 * which uses HTTP polling instead of constant WebSocket connections.
 * 
 * The new system only communicates with the server when there are
 * actual notification updates in the database, reducing server load
 * and improving efficiency.
 * 
 * See notifications-polling.js for the new implementation.
 */

console.log('Note: Old WebSocket-based notifications disabled. Using polling-based notifications instead.');

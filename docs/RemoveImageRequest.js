/**
 * Remove Image Request: a button on a talk page that takes the photograph
 * request off it, as ZackBot's image task (InfoboxSweep's imagesweep) does,
 * for pages it left on User:ZackBot/ImageReport for manual review.
 *
 * It takes out every request it finds, the same three kinds the bot does:
 *   - a WikiProject banner's parameter saying yes: |needs-photo=yes,
 *     |needs-image=y, |image-needed=1 ... (and, with it, a banner's
 *     |photo-details= / |image-details= saying what was wanted);
 *   - {{Photo requested}} or {{Image requested}}, under any of their
 *     redirects (read from the wiki), whatever its parameters say: you have
 *     checked the page by hand;
 *   - a requested-photographs category added by hand.
 * It shows what it will remove and asks before saving.
 *
 * Usage: put this page at User:Zackmann08/scripts/RemoveImageRequest.js
 * and add one line to your common.js:
 *
 *   importScript( 'User:Zackmann08/scripts/RemoveImageRequest.js' );
 *
 * It loads User:Zackmann08/scripts/Helper.js itself, and uses its
 * addParamButton to add the button on every article talk page with a
 * photograph request (one in a requested-photographs category).
 */

/* global mw, jQuery */

// WikiProject banners' names for "this article needs a photograph", as
// normalizeParam gives them: the same as the bot's (PHOTO in
// infoboxsweep/tasks.py).
var IMAGE_REQUEST_PARAMS = [
	'needs-photo', 'needsphoto', 'need-photo', 'needs-photograph', 'needs-photos',
	'needs-image', 'needsimage', 'need-image', 'needs-picture', 'needs-pic',
	'image-needed', 'imageneeded', 'photo-needed', 'photoneeded', 'picture-needed',
	'image-requested', 'photo-requested', 'image-request', 'imagerequest',
	'photo-request', 'photorequest', 'reqphoto', 'req-photo', 'reqimage', 'photo'
];
// Words that, in another parameter of a banner asking for a photo, say what
// was wanted (|photo-details=the dome at night): removed with the request.
var IMAGE_DETAIL_WORDS = [ 'photo', 'image', 'picture' ];
// The values Module:Yesno reads as yes.
var IMAGE_REQUEST_YES = [ 'yes', 'y', 'true', 't', 'on', '1' ];
var IMAGE_REQUEST_TEMPLATES = [ 'Photo requested', 'Image requested' ];

/** Whether a category name (without Category:) is a photograph request
 * category: as the bot decides, a photo word and a request word. */
function isImageRequestCategory( name ) {
	name = name.toLowerCase();
	return /photograph|photo|image|picture/.test( name ) && /request|need/.test( name );
}

/** Whether this page is a talk page of an article in a photograph request
 * category: where the button goes. */
function isImageRequestPage() {
	return mw.config.get( 'wgNamespaceNumber' ) === 1 &&
		mw.config.get( 'wgAction' ) === 'view' &&
		( mw.config.get( 'wgCategories' ) || [] ).some( isImageRequestCategory );
}

function stripComments( text ) {
	return text.replace( /<!--[\s\S]*?(?:-->|$)/g, '' );
}

/** A template's name, as a title without Template:. */
function normalizeTemplateName( name ) {
	name = stripComments( name ).replace( /_/g, ' ' ).replace( /\s+/g, ' ' ).trim();
	name = name.replace( /^:?\s*template\s*:\s*/i, '' );
	return name.charAt( 0 ).toUpperCase() + name.slice( 1 );
}

/** A parameter name for comparing: lower case, spaces and underscores as
 * hyphens. */
function normalizeParam( name ) {
	return stripComments( name ).trim().toLowerCase().replace( /[\s_]+/g, '-' );
}

function isYes( value ) {
	return IMAGE_REQUEST_YES.indexOf( stripComments( value ).trim().toLowerCase() ) !== -1;
}

/** Every {{template}} in text, nested ones too: [{start, end}], end just
 * after its }}. Comments and nowiki are skipped. */
function findTemplates( text ) {
	var found = [], stack = [], i = 0, close;
	while ( i < text.length ) {
		if ( text.startsWith( '<!--', i ) ) {
			close = text.indexOf( '-->', i + 4 );
			i = close === -1 ? text.length : close + 3;
		} else if ( /^<nowiki\b/i.test( text.slice( i, i + 8 ) ) ) {
			close = text.toLowerCase().indexOf( '</nowiki>', i );
			i = close === -1 ? text.length : close + 9;
		} else if ( text.startsWith( '{{', i ) ) {
			stack.push( i );
			i += 2;
		} else if ( text.startsWith( '}}', i ) && stack.length ) {
			found.push( { start: stack.pop(), end: i + 2 } );
			i += 2;
		} else {
			i++;
		}
	}
	return found.sort( function ( a, b ) {
		return a.start - b.start;
	} );
}

/** A template call's text split at its own pipes (not those of templates
 * or links inside it): [name, param, param ...], without the braces. */
function splitTemplate( call ) {
	var inner = call.slice( 2, -2 ), parts = [], depth = 0, from = 0, i, two;
	for ( i = 0; i < inner.length; i++ ) {
		two = inner.substr( i, 2 );
		if ( two === '{{' || two === '[[' ) {
			depth++;
			i++;
		} else if ( ( two === '}}' || two === ']]' ) && depth > 0 ) {
			depth--;
			i++;
		} else if ( inner[ i ] === '|' && depth === 0 ) {
			parts.push( inner.slice( from, i ) );
			from = i + 1;
		}
	}
	parts.push( inner.slice( from ) );
	return parts;
}

/** Remove the piece of text from start to end; and its line, if nothing
 * else is left on it. */
function cutOut( text, start, end ) {
	var lineStart = text.lastIndexOf( '\n', start - 1 ) + 1,
		lineEnd = text.indexOf( '\n', end ),
		before = text.slice( lineStart, start ),
		after = text.slice( end, lineEnd === -1 ? text.length : lineEnd );
	if ( !before.trim() && !after.trim() ) {
		return text.slice( 0, lineStart ) + text.slice( lineEnd === -1 ? text.length : lineEnd + 1 );
	}
	return text.slice( 0, start ) + text.slice( end );
}

/** One request out of text: {text, removed} with what was taken out
 * described, or null if there's none. */
function removeOneImageRequest( text, templateNames ) {
	var templates = findTemplates( text ), t, call, parts, name, j, eq, key, asking, kept,
		removed, last, cats, match;
	for ( t = 0; t < templates.length; t++ ) {
		call = text.slice( templates[ t ].start, templates[ t ].end );
		parts = splitTemplate( call );
		name = normalizeTemplateName( parts[ 0 ] );
		if ( templateNames.indexOf( name ) !== -1 ) {
			return { text: cutOut( text, templates[ t ].start, templates[ t ].end ),
				removed: '{{' + name + '}}' };
		}
		asking = [];
		for ( j = 1; j < parts.length; j++ ) {
			eq = parts[ j ].indexOf( '=' );
			if ( eq !== -1 && IMAGE_REQUEST_PARAMS.indexOf( normalizeParam( parts[ j ].slice( 0, eq ) ) ) !== -1 &&
					isYes( parts[ j ].slice( eq + 1 ) ) ) {
				asking.push( j );
			}
		}
		if ( !asking.length ) {
			continue;
		}
		kept = [ parts[ 0 ] ];
		removed = [];
		for ( j = 1; j < parts.length; j++ ) {
			eq = parts[ j ].indexOf( '=' );
			key = eq === -1 ? '' : normalizeParam( parts[ j ].slice( 0, eq ) );
			if ( asking.indexOf( j ) !== -1 || ( key && IMAGE_REQUEST_PARAMS.indexOf( key ) === -1 &&
					IMAGE_DETAIL_WORDS.some( function ( w ) { return key.indexOf( w ) !== -1; } ) &&
					/details|description|request|what|subject/.test( key ) ) ) {
				removed.push( parts[ j ].trim() );
				// Keep the banner's closing }} on its own line.
				if ( j === parts.length - 1 && /\n\s*$/.test( parts[ j ] ) ) {
					last = kept.length - 1;
					if ( !/\n\s*$/.test( kept[ last ] ) ) {
						kept[ last ] = kept[ last ].replace( /[ \t]*$/, '' ) + '\n';
					}
				}
			} else {
				kept.push( parts[ j ] );
			}
		}
		return { text: text.slice( 0, templates[ t ].start ) + '{{' + kept.join( '|' ) + '}}' +
			text.slice( templates[ t ].end ),
			removed: removed.join( ', ' ) + ' from {{' + normalizeTemplateName( parts[ 0 ] ) + '}}' };
	}
	cats = /\[\[\s*Category\s*:\s*([^|\]]+)(?:\|[^\]]*)?\]\]/gi;
	while ( ( match = cats.exec( text ) ) !== null ) {
		if ( isImageRequestCategory( match[ 1 ] ) ) {
			return { text: cutOut( text, match.index, match.index + match[ 0 ].length ),
				removed: '[[Category:' + match[ 1 ].trim() + ']]' };
		}
	}
	return null;
}

/** text without any of its photograph requests: {text, removed: [...]}. */
function removeImageRequests( text, templateNames ) {
	var removed = [], step, n;
	for ( n = 0; n < 100; n++ ) {
		step = removeOneImageRequest( text, templateNames );
		if ( !step ) {
			break;
		}
		text = step.text;
		removed.push( step.removed );
	}
	return { text: text, removed: removed };
}

/** The names the request templates go by: each, and its redirects. */
function imageRequestTemplateNames( api ) {
	return api.get( {
		action: 'query',
		prop: 'redirects',
		titles: IMAGE_REQUEST_TEMPLATES.map( function ( t ) { return 'Template:' + t; } ).join( '|' ),
		rdnamespace: 10,
		rdlimit: 'max',
		formatversion: 2
	} ).then( function ( data ) {
		var names = IMAGE_REQUEST_TEMPLATES.slice();
		( data.query.pages || [] ).forEach( function ( page ) {
			( page.redirects || [] ).forEach( function ( r ) {
				names.push( normalizeTemplateName( r.title ) );
			} );
		} );
		return names;
	} );
}

/** The button: show what will come off the talk page, ask, and save. */
function RemoveImageRequest() {
	mw.loader.using( [ 'mediawiki.api', 'mediawiki.util' ] ).then( function () {
		var api = new mw.Api(),
			title = mw.config.get( 'wgPageName' ),
			article = mw.config.get( 'wgTitle' );
		imageRequestTemplateNames( api ).then( function ( names ) {
			api.edit( title, function ( revision ) {
				var result = removeImageRequests( revision.content, names ), summary;
				if ( !result.removed.length ) {
					return jQuery.Deferred().reject( 'none' );
				}
				if ( !window.confirm( 'Remove from this talk page:\n\n• ' + result.removed.join( '\n• ' ) ) ) {
					return jQuery.Deferred().reject( 'cancelled' );
				}
				summary = 'Removing photograph request (' + result.removed.join( '; ' ) +
					'): [[' + article + ']] has a photograph (checked by hand)';
				return { text: result.text, summary: summary.slice( 0, 490 ), minor: true };
			} ).then( function () {
				mw.notify( 'Photograph request removed.' );
				window.location.reload();
			}, function ( error ) {
				if ( error === 'none' ) {
					mw.notify( 'No photograph request found on this page.', { type: 'warn' } );
				} else if ( error !== 'cancelled' ) {
					mw.notify( 'Could not save: ' + error, { type: 'error' } );
				}
			} );
		} );
	} );
}

// Add the button, with Helper.js's addParamButton, on article talk pages
// with a photograph request.
mw.loader.using( [ 'mediawiki.util' ] ).then( function () {
	if ( !isImageRequestPage() ) {
		return;
	}
	mw.loader.getScript( mw.util.wikiScript() + '?title=User:Zackmann08/scripts/Helper.js&action=raw&ctype=text/javascript' ).done( function () {
		jQuery( document ).ready( function () {
			addParamButton( 'removeImageRequest', 'Remove Image Request', 'Remove Request', RemoveImageRequest );
		} );
	} );
} );

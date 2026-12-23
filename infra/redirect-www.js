// CloudFront viewer-request function: send every other name to the primary domain, and a page's address without its
// trailing slash to the one with it, in one redirect with the query kept. A page's address is then read from its
// index.html, which S3 doesn't do itself. Terraform fills in the domain (site.tf).
function handler(event) {
  var request = event.request;
  var lastPart = request.uri.substring(request.uri.lastIndexOf('/') + 1);
  var uri = lastPart && lastPart.indexOf('.') === -1 ? request.uri + '/' : request.uri;
  if (request.headers.host.value === '${domain}' && uri === request.uri) {
    if (!lastPart) {
      request.uri += 'index.html';
    }
    return request;
  }
  var query = [];
  for (var name in request.querystring) {
    var parameter = request.querystring[name];
    var values = parameter.multiValue ? parameter.multiValue : [parameter];
    for (var i = 0; i < values.length; i++) {
      query.push(name + '=' + values[i].value);
    }
  }
  var location = 'https://${domain}' + uri + (query.length ? '?' + query.join('&') : '');
  return {
    statusCode: 301,
    statusDescription: 'Moved Permanently',
    headers: {location: {value: location}},
  };
}
